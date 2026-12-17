import io
import os
import json
import queue
import re
import subprocess
import threading
import time
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import requests
import sounddevice as sd

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

RUTA_PIPER = "./piper/piper.exe"
VOZ_INGLES = "./piper/en_US-lessac-medium.onnx"
VOZ_ESPANOL = "./piper/es_ES-davefx-medium.onnx"
VELOCIDAD_VOZ = "0.88"

# IDs verificados en tu sistema (MME)
MIC_REAL_ID = 1                  # Micrófono (Trust Headset)
AURICULARES_REALES_ID = 14       # Altavoces (Trust Headset) - 44100 Hz
CABLE_IDA_IN_ID = 18             # CABLE Input (VB-Audio Virtual Cable) -> hacia Meet
CABLE_VUELTA_OUT_ID = 2          # Voicemeeter Out B1 -> desde Meet

SAMPLE_RATE = 16000
UMBRAL_TU_MICRO = 0.012
UMBRAL_MEET_ENTRADA = 0.015

# Parámetros de traducción simultánea continua
MICRO_PAUSA_CORTE = 0.16         # Respiro mínimo entre palabras para cortar un fragmento
SEGUNDOS_IDEAL_FRAGMENTO = 2.0   # A partir de 2s busca el primer micro-respiro para enviar
SEGUNDOS_MAX_FRAGMENTO = 3.2     # Corte forzado si hablas sin respirar
DURACION_MINIMA_SEG = 0.45

ALUCINACIONES = {
    "thank you.", "thank you", "you", "bye.", "bye",
    "gracias.", "gracias", "subtítulos por la comunidad de amara.org",
    "subtitles by the amara.org community"
}

URL_BASE = "https://" + "api." + "groq." + "com/openai/v1"
sesion_http = requests.Session()
sesion_http.headers.update({"Authorization": f"Bearer {GROQ_API_KEY}"})

cola_voz_hacia_reunion = queue.Queue()
cola_voz_hacia_ti = queue.Queue()

exec_tu = ThreadPoolExecutor(max_workers=1)
exec_ellos = ThreadPoolExecutor(max_workers=1)

def audio_a_wav_bytes(audio_np):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes((audio_np * 32767).astype(np.int16).tobytes())
    buffer.seek(0)
    return buffer

class CanalTraductorContinuo:
    def __init__(self, idioma_origen, idioma_destino, cola_salida, etiqueta):
        self.idioma_origen = idioma_origen
        self.idioma_destino = idioma_destino
        self.cola_salida = cola_salida
        self.etiqueta = etiqueta
        self.historial_orig = deque(maxlen=3)
        self.historial_trad = deque(maxlen=3)

    def procesar_fragmento(self, audio_np):
        t0 = time.time()
        wav_buffer = audio_a_wav_bytes(audio_np)
        prompt_whisper = " ".join(self.historial_orig)[-150:]

        try:
            res_stt = sesion_http.post(
                f"{URL_BASE}/audio/transcriptions",
                files={"file": ("audio.wav", wav_buffer, "audio/wav")},
                data={
                    "model": "whisper-large-v3-turbo",
                    "language": self.idioma_origen,
                    "prompt": prompt_whisper,
                    "response_format": "json"
                },
                timeout=4
            )
            if res_stt.status_code == 429:
                print(f"[{self.etiqueta}] Límite RPM de Groq alcanzado, saltando fragmento...")
                return
            if res_stt.status_code != 200:
                return

            texto_original = res_stt.json().get("text", "").strip()
            if texto_original.lower() in ALUCINACIONES or len(texto_original) < 3:
                return

            destino = "English" if self.idioma_destino == "en" else "Spanish"
            contexto_previo = " ".join(self.historial_trad)

            system_msg = (
                f"You are a simultaneous interpreter translating to {destino}. "
                "Translate ONLY the new user fragment naturally so it continues the previous context seamlessly. "
                "Do not repeat the previous context. Output ONLY the translation."
            )
            user_msg = f"Previous context: [{contexto_previo}]\nNew fragment to translate: {texto_original}"

            res_llm = sesion_http.post(
                f"{URL_BASE}/chat/completions",
                json={
                    "model": "llama-3.1-8b-instant",
                    "temperature": 0.1,
                    "max_tokens": 120,
                    "stream": True,
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": user_msg}
                    ]
                },
                stream=True,
                timeout=5
            )

            buffer_clausula = ""
            traduccion_completa = ""
            primer_audio_enviado = False

            for linea in res_llm.iter_lines():
                if not linea:
                    continue
                linea_str = linea.decode("utf-8")
                if linea_str.startswith("data: "):
                    datos = linea_str[6:]
                    if datos == "[DONE]":
                        break
                    try:
                        delta = json.loads(datos)["choices"][0]["delta"].get("content", "")
                        buffer_clausula += delta
                        traduccion_completa += delta

                        if re.search(r"[,.;?!]\s*$", buffer_clausula) and len(buffer_clausula.split()) >= 2:
                            trozo = buffer_clausula.strip()
                            if trozo:
                                if not primer_audio_enviado:
                                    lat = round(time.time() - t0, 2)
                                    print(f"[{self.etiqueta}] ({lat}s) {texto_original} --> ", end="", flush=True)
                                    primer_audio_enviado = True
                                print(trozo, end=" ", flush=True)
                                self.cola_salida.put(trozo)
                            buffer_clausula = ""
                    except Exception:
                        pass

            resto = buffer_clausula.strip()
            if resto:
                if not primer_audio_enviado:
                    lat = round(time.time() - t0, 2)
                    print(f"[{self.etiqueta}] ({lat}s) {texto_original} --> ", end="", flush=True)
                print(resto, flush=True)
                self.cola_salida.put(resto)
            elif primer_audio_enviado:
                print()

            if traduccion_completa.strip():
                self.historial_orig.append(texto_original)
                self.historial_trad.append(traduccion_completa.strip())

        except Exception as e:
            print(f"\n[Error en {self.etiqueta}]: {e}")

def remuestrear_a_44k(audio_22k):
    """Adapta el audio de Piper (22050 Hz) a 44100 Hz nativos (x2 exacto)."""
    return np.repeat(audio_22k, 2).astype(np.int16)

class PiperPersistente:
    """Mantiene piper.exe cargado en memoria y reproduce el flujo de audio en tiempo real."""
    def __init__(self, cola, modelo_voz, dispositivo_salida, modo_auriculares, etiqueta):
        self.cola = cola
        self.modelo_voz = modelo_voz
        self.dispositivo_salida = dispositivo_salida
        self.modo_auriculares = modo_auriculares
        self.etiqueta = etiqueta
        self.proceso = None
        self.lock = threading.Lock()
        self._iniciar_proceso()

    def _iniciar_proceso(self):
        comando = [RUTA_PIPER, "--model", self.modelo_voz, "--length_scale", VELOCIDAD_VOZ, "--output_raw"]
        self.proceso = subprocess.Popen(
            comando,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0
        )

    def _hilo_lector_audio(self):
        fs = 44100 if self.modo_auriculares else 22050
        canales = 2 if self.modo_auriculares else 1
        tamano_bloque_bytes = 4096

        try:
            with sd.OutputStream(samplerate=fs, device=self.dispositivo_salida, channels=canales, dtype="int16") as stream:
                while True:
                    if self.proceso is None or self.proceso.stdout is None:
                        time.sleep(0.05)
                        continue

                    datos_crudos = self.proceso.stdout.read(tamano_bloque_bytes)
                    if not datos_crudos:
                        time.sleep(0.05)
                        continue

                    if len(datos_crudos) % 2 != 0:
                        datos_crudos += self.proceso.stdout.read(1)

                    audio_mono = np.frombuffer(datos_crudos, dtype=np.int16)
                    if len(audio_mono) > 0:
                        if self.modo_auriculares:
                            audio_44k = remuestrear_a_44k(audio_mono)
                            audio_44k = np.clip(audio_44k.astype(np.int32) * 1.6, -32768, 32767).astype(np.int16)
                            audio_final = np.column_stack((audio_44k, audio_44k))
                        else:
                            audio_final = audio_mono

                        stream.write(audio_final)
        except Exception as e:
            print(f"[Error crítico en salida de audio {self.etiqueta} (ID {self.dispositivo_salida})]: {e}")

    def _hilo_escritor_texto(self):
        while True:
            texto = self.cola.get()
            if texto is None:
                break
            try:
                texto_limpio = texto.replace("\n", " ").strip() + "\n"
                with self.lock:
                    if self.proceso.poll() is not None:
                        print(f"[Aviso {self.etiqueta}] Reiniciando Piper en memoria...")
                        self._iniciar_proceso()
                    self.proceso.stdin.write(texto_limpio.encode("utf-8"))
                    self.proceso.stdin.flush()
            except Exception as e:
                print(f"[Error enviando texto a Piper {self.etiqueta}]: {e}")
                with self.lock:
                    self._iniciar_proceso()
            self.cola.task_done()

    def iniciar(self):
        threading.Thread(target=self._hilo_lector_audio, daemon=True).start()
        threading.Thread(target=self._hilo_escritor_texto, daemon=True).start()

def escuchar_continuo(dispositivo_entrada, umbral, canal_traductor, ejecutor):
    q_audio = queue.Queue()

    def callback(indata, frames, time_info, status):
        q_audio.put(indata.copy())

    buffer_frase = []
    bloques_silencio = 0
    bloques_micro_pausa = int(MICRO_PAUSA_CORTE * SAMPLE_RATE / 1024)
    muestras_ideal = int(SEGUNDOS_IDEAL_FRAGMENTO * SAMPLE_RATE)
    muestras_max = int(SEGUNDOS_MAX_FRAGMENTO * SAMPLE_RATE)

    with sd.InputStream(
        samplerate=SAMPLE_RATE, blocksize=1024, device=dispositivo_entrada, channels=1, dtype="float32", callback=callback
    ):
        while True:
            bloque = q_audio.get()
            volumen = np.linalg.norm(bloque) / np.sqrt(len(bloque))

            if volumen > umbral:
                buffer_frase.append(bloque)
                bloques_silencio = 0
            elif len(buffer_frase) > 0:
                buffer_frase.append(bloque)
                bloques_silencio += 1

            total_muestras = len(buffer_frase) * 1024

            if total_muestras > 0:
                corte_natural = (total_muestras >= muestras_ideal and bloques_silencio >= bloques_micro_pausa)
                corte_forzado = (total_muestras >= muestras_max)
                corte_fin_frase = (bloques_silencio >= int(0.45 * SAMPLE_RATE / 1024))

                if corte_natural or corte_forzado or corte_fin_frase:
                    audio_completo = np.concatenate(buffer_frase, axis=0).flatten()
                    buffer_frase = []
                    bloques_silencio = 0

                    if len(audio_completo) / SAMPLE_RATE >= DURACION_MINIMA_SEG:
                        ejecutor.submit(canal_traductor.procesar_fragmento, audio_completo)

if __name__ == "__main__":
    canal_tu_a_ellos = CanalTraductorContinuo("es", "en", cola_voz_hacia_reunion, "TÚ -> ELLOS")
    canal_ellos_a_ti = CanalTraductorContinuo("en", "es", cola_voz_hacia_ti, "ELLOS -> TÚ")

    tts_hacia_reunion = PiperPersistente(cola_voz_hacia_reunion, VOZ_INGLES, CABLE_IDA_IN_ID, False, "TÚ->ELLOS")
    tts_hacia_ti = PiperPersistente(cola_voz_hacia_ti, VOZ_ESPANOL, AURICULARES_REALES_ID, True, "ELLOS->TÚ")

    tts_hacia_reunion.iniciar()
    tts_hacia_ti.iniciar()

    threading.Thread(
        target=escuchar_continuo, args=(MIC_REAL_ID, UMBRAL_TU_MICRO, canal_tu_a_ellos, exec_tu), daemon=True
    ).start()
    threading.Thread(
        target=escuchar_continuo, args=(CABLE_VUELTA_OUT_ID, UMBRAL_MEET_ENTRADA, canal_ellos_a_ti, exec_ellos), daemon=True
    ).start()

    time.sleep(0.3)
    cola_voz_hacia_ti.put("Sistema simultáneo en memoria listo.")

    print("\n⚡ Traductor SIMULTÁNEO (44.1kHz + Piper Persistente) activo (Ctrl+C para salir)...")
    try:
        while True:
            threading.Event().wait(1)
    except KeyboardInterrupt:
        print("\nTraductor detenido.")
