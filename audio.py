import queue
import subprocess
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd

from config import (
    DURACION_MINIMA_SEG,
    MICRO_PAUSA_CORTE,
    RUTA_PIPER,
    SAMPLE_RATE,
    SEGUNDOS_IDEAL_FRAGMENTO,
    SEGUNDOS_MAX_FRAGMENTO,
    VELOCIDAD_VOZ,
)


def trabajador_tts(
    cola,
    modelo_voz,
    dispositivo_salida,
    modo_auriculares,
    etiqueta,
):
    fs = 44100 if modo_auriculares else 22050

    with sd.OutputStream(
        samplerate=fs,
        device=dispositivo_salida,
        channels=1,
        dtype="int16",
    ) as stream:
        while True:
            texto = cola.get()
            if texto is None:
                break
            try:
                comando = [
                    RUTA_PIPER,
                    "--model",
                    modelo_voz,
                    "--length_scale",
                    VELOCIDAD_VOZ,
                    "--output_raw",
                ]
                proceso = subprocess.Popen(
                    comando,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                audio_crudo, _ = proceso.communicate(
                    input=texto.encode("utf-8")
                )
                audio_mono = np.frombuffer(audio_crudo, dtype=np.int16)

                if len(audio_mono) > 0:
                    audio_final = (
                        np.repeat(audio_mono, 2).astype(np.int16)
                        if modo_auriculares
                        else audio_mono
                    )
                    stream.write(audio_final)
                    print(f"[Audio OK {etiqueta}] Reproducido: {texto}")
            except Exception as e:
                print(
                    f"[Error Audio {etiqueta} "
                    f"(ID {dispositivo_salida})]: {e}"
                )
            cola.task_done()


def escuchar_continuo(
    dispositivo_entrada,
    umbral,
    canal_traductor,
    ejecutor,
):
    q_audio = queue.Queue()

    def callback(indata, frames, time_info, status):
        q_audio.put(indata.copy())

    pre_buffer = deque(maxlen=2)
    buffer_frase = []
    bloques_silencio = 0
    bloques_micro_pausa = int(
        MICRO_PAUSA_CORTE * SAMPLE_RATE / 1024
    )
    muestras_ideal = int(
        SEGUNDOS_IDEAL_FRAGMENTO * SAMPLE_RATE
    )
    muestras_max = int(
        SEGUNDOS_MAX_FRAGMENTO * SAMPLE_RATE
    )

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        blocksize=1024,
        device=dispositivo_entrada,
        channels=1,
        dtype="float32",
        callback=callback,
    ):
        while True:
            bloque = q_audio.get()
            volumen = np.linalg.norm(bloque) / np.sqrt(len(bloque))

            if volumen > umbral:
                if len(buffer_frase) == 0:
                    print(
                        f"[🎙️ {canal_traductor.etiqueta}] "
                        "Capturando voz..."
                    )
                    buffer_frase.extend(pre_buffer)
                buffer_frase.append(bloque)
                bloques_silencio = 0
            elif len(buffer_frase) > 0:
                buffer_frase.append(bloque)
                bloques_silencio += 1
            else:
                pre_buffer.append(bloque)

            total_muestras = len(buffer_frase) * 1024

            if total_muestras > 0:
                corte_natural = (
                    total_muestras >= muestras_ideal
                    and bloques_silencio >= bloques_micro_pausa
                )
                corte_forzado = total_muestras >= muestras_max
                corte_fin_frase = (
                    bloques_silencio
                    >= int(0.30 * SAMPLE_RATE / 1024)
                )

                if (
                    corte_natural
                    or corte_forzado
                    or corte_fin_frase
                ):
                    audio_completo = np.concatenate(
                        buffer_frase,
                        axis=0,
                    ).flatten()
                    buffer_frase = (
                        buffer_frase[-3:]
                        if corte_forzado
                        else []
                    )
                    bloques_silencio = 0

                    if (
                        len(audio_completo) / SAMPLE_RATE
                        >= DURACION_MINIMA_SEG
                    ):
                        ejecutor.submit(
                            canal_traductor.procesar_fragmento,
                            audio_completo,
                        )
