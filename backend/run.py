import os
import threading
import warnings
import webbrowser

warnings.filterwarnings("ignore")

from app.main import create_app

if __name__ == "__main__":

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    print("Обучение модели (несколько секунд)…", flush=True)

    app = create_app()
    url = f"http://{host}:{port}"
    print(f"Готово. Откройте {url}  (остановить: Ctrl+C)", flush=True)

    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    app.run(host=host, port=port, debug=False, threaded=True)
