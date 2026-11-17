"""Точка запуска веб-приложения полного узла №4."""
from __future__ import annotations
import argparse
import logging
import socket
import sys

def local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("192.0.2.1", 80))
        value = sock.getsockname()[0]
        sock.close()
        return value
    except OSError:
        return "127.0.0.1"

def main() -> None:
    if sys.version_info[:2] != (3, 12):
        raise SystemExit(
            f"Для совместимости с протоколом требуется Python 3.12; сейчас {sys.version.split()[0]}"
        )
    from backend.app import create_app
    from backend.node_service import Node4Service
    from knowledgecoin.params import PRESETS

    parser = argparse.ArgumentParser(description="KnowledgeCoin — приложение Узла №4")
    parser.add_argument("--host", default="127.0.0.1", help="Адрес привязки; 0.0.0.0 разрешает подключения из локальной сети")
    parser.add_argument("--port", type=int, default=5004)
    parser.add_argument("--network", choices=sorted(PRESETS), default="demo")
    parser.add_argument("--data", default="data/node_4")
    parser.add_argument("--peer", action="append", default=[], help="Seed-узел; параметр можно повторить")
    parser.add_argument("--advertise-url", default=None, help="Адрес этого узла, видимый другим участникам")
    args = parser.parse_args()
    advertised = args.advertise_url or f"http://{local_ip() if args.host == '0.0.0.0' else args.host}:{args.port}"
    service = Node4Service(host=args.host, port=args.port, data_dir=args.data,
                           network=args.network, peers=args.peer, advertised_url=advertised)
    app = create_app(service)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    print(f"Узел №4 запущен: http://127.0.0.1:{args.port}")
    print(f"Адрес для других узлов: {service.url}")
    print(f"Сеть: {service.node.params.name}; высота: {service.node.bc.height}")
    print(f"Папка данных: {service.data_dir.resolve()}")
    try:
        app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    finally:
        service.stop()

if __name__ == "__main__":
    main()
