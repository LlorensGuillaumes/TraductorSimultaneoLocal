import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from audio import escuchar_continuo, trabajador_tts
from config import (
    AURICULARES_REALES_ID,
    CABLE_IDA_IN_ID,
    CABLE_VUELTA_OUT_ID,
    MIC_REAL_ID,
    UMBRAL_MEET_ENTRADA,
    UMBRAL_TU_MICRO,
    VOZ_ESPANOL,
    VOZ_INGLES,
)
from translator import CanalTraductorContinuo, inicializar_traduccion


inicializar_traduccion()

cola_voz_hacia_reunion = queue.Queue(maxsize=1)
cola_voz_hacia_ti = queue.Queue(maxsize=1)

exec_tu = ThreadPoolExecutor(max_workers=1)
exec_ellos = ThreadPoolExecutor(max_workers=1)

if __name__ == "__main__":
    canal_tu_a_ellos = CanalTraductorContinuo("es", "en", cola_voz_hacia_reunion, "TÚ -> ELLOS")
    canal_ellos_a_ti = CanalTraductorContinuo("en", "es", cola_voz_hacia_ti, "ELLOS -> TÚ")

    threading.Thread(
        target=trabajador_tts, args=(cola_voz_hacia_reunion, VOZ_INGLES, CABLE_IDA_IN_ID, False, "TÚ->ELLOS"), daemon=True
    ).start()
    threading.Thread(
        target=trabajador_tts, args=(cola_voz_hacia_ti, VOZ_ESPANOL, AURICULARES_REALES_ID, True, "ELLOS->TÚ"), daemon=True
    ).start()

    threading.Thread(
        target=escuchar_continuo, args=(MIC_REAL_ID, UMBRAL_TU_MICRO, canal_tu_a_ellos, exec_tu), daemon=True
    ).start()
    threading.Thread(
        target=escuchar_continuo, args=(CABLE_VUELTA_OUT_ID, UMBRAL_MEET_ENTRADA, canal_ellos_a_ti, exec_ellos), daemon=True
    ).start()

    time.sleep(0.5)
    cola_voz_hacia_ti.put("Sistema de traducción listo.")

    print("\n⚡ Traductor SIMULTÁNEO 100% LOCAL activo (Ctrl+C para salir)...")
    try:
        while True:
            threading.Event().wait(1)
    except KeyboardInterrupt:
        print("\nTraductor detenido.")
