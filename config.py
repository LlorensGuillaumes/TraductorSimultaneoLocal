import os


os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"


RUTA_PIPER = "./piper/piper.exe"
VOZ_INGLES = "./piper/en_US-ryan-medium.onnx"
VOZ_ESPANOL = "./piper/es_ES-davefx-medium.onnx"
VELOCIDAD_VOZ = "0.74"

MIC_REAL_ID = 1
AURICULARES_REALES_ID = 14
CABLE_IDA_IN_ID = 18
CABLE_VUELTA_OUT_ID = 2

SAMPLE_RATE = 16000
UMBRAL_TU_MICRO = 0.018
UMBRAL_MEET_ENTRADA = 0.008

MICRO_PAUSA_CORTE = 0.25
SEGUNDOS_IDEAL_FRAGMENTO = 1.8
SEGUNDOS_MAX_FRAGMENTO = 3.5
DURACION_MINIMA_SEG = 0.65

ALUCINACIONES = {
    "thank you.", "thank you", "you", "bye.", "bye",
    "gracias.", "gracias", "subtítulos por la comunidad de amara.org",
    "subtitles by the amara.org community",
    "um...", "um", "uh...", "uh", "so...", "so", "like...", "like"
}
