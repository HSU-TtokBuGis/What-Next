"""휴대폰 테스트용 HTTPS (자체 서명 인증서).

휴대폰 브라우저는 HTTPS(secure context)에서만 카메라(getUserMedia)·마이크를 허용한다.
같은 Wi-Fi에서 `whatnext_server.py --host 0.0.0.0 --https`로 띄우면, 이 모듈이 PC의 LAN IP를 SAN에 넣은 인증서를
openssl(Git for Windows에 포함)로 만들고 서버 소켓을 TLS로 감싼다. 무료, 외부 서비스 없음.
휴대폰에서는 처음 한 번 '안전하지 않음' 경고를 '계속'으로 넘기면 된다 (테스트 전용, 배포에 쓰지 말 것).
"""

import ipaddress
import shutil
import socket
import ssl
import subprocess
from pathlib import Path

GIT_OPENSSL = [Path(r"C:\Program Files\Git\mingw64\bin\openssl.exe"), Path(r"C:\Program Files\Git\usr\bin\openssl.exe")]


def lan_ips():
    """사설·공인 IPv4 (루프백·링크로컬·WSL 가상 어댑터 대역 제외)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:                                    # 기본 경로 인터페이스 (패킷은 보내지 않음)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    out = []
    for ip in sorted(ips):
        a = ipaddress.ip_address(ip)
        if a.is_loopback or a.is_link_local or a in ipaddress.ip_network("172.16.0.0/12"):   # 172.16/12 = WSL·Docker
            continue
        out.append(ip)
    return out


def _openssl():
    exe = shutil.which("openssl")
    if exe:
        return exe
    for p in GIT_OPENSSL:
        if p.is_file():
            return str(p)
    raise SystemExit("openssl을 찾지 못했습니다. Git for Windows를 설치하거나 PATH에 openssl을 추가하세요.")


def ensure_cert(cert_dir):
    """cert_dir/{cert,key}.pem. 현재 LAN IP가 SAN에 없으면 다시 만든다."""
    cert_dir = Path(cert_dir)
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert, key, sans_file = cert_dir / "cert.pem", cert_dir / "key.pem", cert_dir / "san.txt"
    ips = ["127.0.0.1", *lan_ips()]
    san = ",".join(["DNS:localhost", *[f"IP:{ip}" for ip in ips]])
    if cert.is_file() and key.is_file() and sans_file.is_file() and sans_file.read_text() == san:
        return cert, key
    subprocess.run([_openssl(), "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "30",
                    "-keyout", str(key), "-out", str(cert), "-subj", "/CN=whatnext-test",
                    "-addext", f"subjectAltName={san}"], check=True, capture_output=True)
    sans_file.write_text(san)
    return cert, key


def wrap_https(httpd, cert_dir):
    cert, key = ensure_cert(cert_dir)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    # 핸드셰이크를 accept(메인 스레드)가 아니라 요청 스레드의 첫 읽기에서 → 느린 휴대폰 하나가 서버 전체를 막지 않는다
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True, do_handshake_on_connect=False)
    base = httpd.handle_error

    def handle_error(request, client_address):     # http:// 로 잘못 접속·인증서 경고에서 취소 → 조용히 무시
        import sys
        if isinstance(sys.exc_info()[1], (ssl.SSLError, ConnectionResetError, ConnectionAbortedError)):
            return
        base(request, client_address)
    httpd.handle_error = handle_error
    return cert
