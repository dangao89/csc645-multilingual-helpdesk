#!/bin/bash
# ffmpeg now comes from the imageio-ffmpeg pip package (requirements.txt),
# so it is no longer installed with apt-get on every start (F1 CPU quota).
if [ -f antenv/bin/activate ]; then
  source antenv/bin/activate
else
  pip install -r requirements.txt
fi
gunicorn --bind=0.0.0.0 --timeout 600 app:app