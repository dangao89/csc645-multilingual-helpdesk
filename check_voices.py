"""Part I Track 1 step 3: check that every voice in app.py's VOICES table exists on Azure.
Reads VOICES straight from app.py (without starting the app), synthesizes one short
sentence per voice, prints OK/FAIL. Uses the Speech key from .env (never printed); saves no audio.
Run: python check_voices.py
"""
import ast, os
from dotenv import load_dotenv
import azure.cognitiveservices.speech as speechsdk

# read the VOICES dict from app.py as plain data
APP_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")   # beside this script (ChatGPT review)
tree = ast.parse(open(APP_PY, encoding="utf-8").read())
VOICES = next(ast.literal_eval(n.value) for n in tree.body
              if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "VOICES")

TEXT = {"en-US": "Hello, a staff member will help you shortly.",
        "zh-CN": "您好，工作人员马上会来帮助您。",
        "es-ES": "Hola, un miembro del personal le ayudará en breve.",
        "ko-KR": "안녕하세요, 곧 직원이 도와드리겠습니다.",
        "ja-JP": "こんにちは、すぐにスタッフがお手伝いします。",
        "fr-FR": "Bonjour, un membre du personnel va vous aider.",
        "de-DE": "Hallo, ein Mitarbeiter wird Ihnen gleich helfen.",
        "pt-BR": "Olá, um funcionário vai ajudar você em breve.",
        "ru-RU": "Здравствуйте, сотрудник скоро вам поможет.",
        "it-IT": "Buongiorno, un membro del personale la aiuterà a breve."}

load_dotenv()
cfg = speechsdk.SpeechConfig(subscription=os.getenv("AZURE_SPEECH_KEY"),
                             region=os.getenv("AZURE_SPEECH_REGION"))
ok = bad = 0
for lang, voices in VOICES.items():
    for name, persona in voices:
        cfg.speech_synthesis_voice_name = name
        r = speechsdk.SpeechSynthesizer(speech_config=cfg, audio_config=None).speak_text_async(TEXT[lang]).get()
        if r.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
            ok += 1
            print(f"OK    {lang}  {name:28s} {persona:10s} {len(r.audio_data)} bytes")
        else:
            bad += 1
            print(f"FAIL  {lang}  {name:28s} {persona:10s} {r.cancellation_details.error_details[:80]}")
print(f"\n{ok} OK, {bad} FAIL")
