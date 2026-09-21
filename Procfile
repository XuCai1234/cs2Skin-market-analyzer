web: gunicorn src.web_server:app --bind 0.0.0.0:$PORT --worker-class=gthread --workers=2 --threads=4 --timeout=30
