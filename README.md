# Traductor simultaneo local

Aplicacion de traduccion simultanea en Windows que captura dos fuentes de
audio, traduce el habla entre ingles y espanol con modelos locales y reproduce
la voz traducida mediante Piper.

## Requisitos

- Windows
- Python 3.10 o posterior
- Dispositivos de audio configurados en el sistema
- Los ejecutables y modelos de Piper descargados localmente en `piper/`

Instala las dependencias:

```powershell
python -m pip install -r requirements.txt
```

## Instalacion despues de clonar

El repositorio excluye `.env`, `venv/` y `piper/` mediante `.gitignore`.
Tras clonar, instala las dependencias y prepara los archivos locales antes de
iniciar el traductor:

1. Crea y activa un entorno virtual:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Descarga el paquete de Windows desde
   [Piper Releases](https://github.com/rhasspy/piper/releases). Extrae el
   contenido dentro de `piper/` para que existan `piper.exe` y sus DLL
   asociadas en esa carpeta.

3. Descarga las voces configuradas en `config.py`:

   - [Ingles: en_US-ryan-medium](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/ryan/medium)
   - [Español: es_ES-davefx-medium](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/davefx/medium)

   Coloca junto a `piper.exe` estos cuatro archivos:

   ```text
   piper/
   ├── piper.exe
   ├── en_US-ryan-medium.onnx
   ├── en_US-ryan-medium.onnx.json
   ├── es_ES-davefx-medium.onnx
   ├── es_ES-davefx-medium.onnx.json
   └── espeak-ng-data/
   ```

   `espeak-ng-data/` debe conservarse dentro de `piper/`, tal como aparece en
   el paquete oficial de Piper.

Los archivos de `piper/` funcionan como las carpetas de dependencias pesadas
de otros proyectos: no se versionan y deben restaurarse localmente después de
clonar. Las dependencias Python sí se pueden reproducir con `requirements.txt`.

## Archivos principales

- `traductor.py`: inicia los canales de audio y traduccion.
- `config.py`: rutas, IDs de dispositivos, umbrales y constantes.
- `translator.py`: carga Whisper y Argos Translate, procesa el habla y traduce.
- `audio.py`: captura fragmentos de audio y reproduce el resultado con Piper.
- `test_audio.py`: prueba independiente basada en Groq. Necesita la variable
  de entorno `GROQ_API_KEY`.

## Ejecucion

Ejecuta el traductor principal:

```powershell
python traductor.py
```

Para detenerlo, pulsa `Ctrl+C`.

Antes de ejecutar `test_audio.py`, configura la clave fuera del codigo:

```powershell
$env:GROQ_API_KEY = "tu_clave"
python test_audio.py
```

La variable solo existe durante la sesion de PowerShell actual. No incluyas la
clave en archivos versionados.

## Dispositivos de audio

Los IDs utilizados actualmente se encuentran en `config.py`:

- `MIC_REAL_ID`: microfono del usuario.
- `AURICULARES_REALES_ID`: auriculares o altavoces reales.
- `CABLE_IDA_IN_ID`: entrada virtual hacia la reunion.
- `CABLE_VUELTA_OUT_ID`: salida virtual desde la reunion.

Estos valores pueden diferir en otros equipos. Comprueba los dispositivos
disponibles desde Python:

```powershell
python -c "import sounddevice as sd; print(sd.query_devices())"
```

## Funcionamiento

1. Captura el habla del microfono en espanol y del cable de entrada en ingles.
2. Segmenta el audio segun silencio, fragmento ideal y limite maximo.
3. Whisper transcribe cada fragmento.
4. Argos Translate traduce entre espanol e ingles.
5. Piper genera el audio sintetizado y lo envia al dispositivo configurado.

Los parametros de segmentacion, muestreo y voz pueden modificarse en
`config.py`.
