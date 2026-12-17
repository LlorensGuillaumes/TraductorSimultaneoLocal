import queue
import threading
import time

import argostranslate.package
import argostranslate.translate
import numpy as np
from faster_whisper import WhisperModel

from config import ALUCINACIONES, SAMPLE_RATE


lock_whisper = threading.Lock()
modelo_whisper = None


def preparar_argos():
    instalados = {
        (p.from_code, p.to_code)
        for p in argostranslate.package.get_installed_packages()
    }
    pares_necesarios = {("en", "es"), ("es", "en")}
    if not pares_necesarios.issubset(instalados):
        print("Descargando paquetes de traducción local (en <-> es)...")
        argostranslate.package.update_package_index()
        disponibles = argostranslate.package.get_available_packages()
        for origen, destino in pares_necesarios - instalados:
            pkg = next(
                p
                for p in disponibles
                if p.from_code == origen and p.to_code == destino
            )
            argostranslate.package.install_from_path(pkg.download())


def inicializar_traduccion():
    global modelo_whisper

    preparar_argos()

    print("Cargando y precalentando modelos locales...")
    modelo_whisper = WhisperModel(
        "tiny",
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
    )

    list(
        modelo_whisper.transcribe(
            np.zeros(SAMPLE_RATE, dtype=np.float32),
            language="en",
        )[0]
    )
    argostranslate.translate.translate("Hello", "en", "es")
    argostranslate.translate.translate("Hola", "es", "en")


class CanalTraductorContinuo:
    def __init__(self, idioma_origen, idioma_destino, cola_salida, etiqueta):
        self.idioma_origen = idioma_origen
        self.idioma_destino = idioma_destino
        self.cola_salida = cola_salida
        self.etiqueta = etiqueta
        self.ultimo_texto = ""

    def procesar_fragmento(self, audio_np):
        t0 = time.time()

        try:
            with lock_whisper:
                segmentos, _ = modelo_whisper.transcribe(
                    audio_np,
                    language=self.idioma_origen,
                    beam_size=1,
                    vad_filter=False,
                    condition_on_previous_text=False,
                )
                texto_original = " ".join(
                    seg.text.strip() for seg in segmentos
                ).strip()

            limpio = texto_original.lower()
            if (
                limpio in ALUCINACIONES
                or len(texto_original) < 3
                or limpio == self.ultimo_texto
            ):
                return

            self.ultimo_texto = limpio

            texto_traducido = argostranslate.translate.translate(
                texto_original,
                self.idioma_origen,
                self.idioma_destino,
            ).strip()
            if not texto_traducido:
                return

            lat = round(time.time() - t0, 2)
            print(
                f"[{self.etiqueta}] ({lat}s) "
                f"{texto_original} --> {texto_traducido}"
            )

            if self.cola_salida.full():
                try:
                    self.cola_salida.get_nowait()
                    self.cola_salida.task_done()
                except queue.Empty:
                    pass
            self.cola_salida.put(texto_traducido)

        except Exception as e:
            print(f"[Error en {self.etiqueta}]: {e}")
