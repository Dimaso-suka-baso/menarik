#!/usr/bin/env python3
"""
BRIDGE - Koneksi P2P dua komputer lewat LAN/Wi-Fi (TCP socket).
Hanya memakai pustaka standar Python 3.8+. Tidak perlu install apa pun.

Pemakaian:
  Komputer A (menunggu)    : python bridge_lan.py tunggu --nama Dimas
  Komputer B (menghubungi) : python bridge_lan.py hubungi 192.168.1.10 --nama Aurora
Ketik pesan lalu Enter. Ketik /keluar untuk berhenti.
"""
import argparse
import json
import socket
import sys
import threading
import time

PORT_DEFAULT = 5050
ENC = "utf-8"
MAX_BARIS = 64 * 1024  # batas satu pesan (byte)


def ip_lokal():
    """Cari IP LAN komputer ini (tidak mengirim paket apa pun)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def bersihkan(teks, batas=500):
    """Buang karakter kontrol agar terminal tidak kacau oleh pesan lawan."""
    return "".join(c for c in str(teks) if c.isprintable())[:batas]


class Sesi:
    def __init__(self, sock, nama_saya):
        self.sock = sock
        self.nama_saya = nama_saya
        self.nama_lawan = "Lawan"
        self.kunci = threading.Lock()
        self.aktif = threading.Event()
        self.aktif.set()
        self.nomor = 0

    # ---- kirim ----
    def kirim(self, obj):
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode(ENC)
        with self.kunci:
            self.sock.sendall(data)

    def kirim_pesan(self, teks):
        self.nomor += 1
        self.kirim({"type": "msg", "id": self.nomor, "text": teks,
                    "time": time.strftime("%H:%M:%S"), "reply_to": None})

    # ---- terima (jalan di thread terpisah) ----
    def loop_terima(self):
        buf = b""
        try:
            while self.aktif.is_set():
                potongan = self.sock.recv(4096)
                if not potongan:
                    break
                buf += potongan
                if b"\n" not in buf and len(buf) > MAX_BARIS:
                    raise ValueError("pesan terlalu besar")
                while b"\n" in buf:
                    baris, buf = buf.split(b"\n", 1)
                    self.proses(baris)
        except (OSError, ValueError) as e:
            if self.aktif.is_set():
                print(f"\n[!] Koneksi bermasalah: {e}")
        finally:
            if self.aktif.is_set():
                print("\n[!] Koneksi terputus. Tekan Enter untuk keluar.")
            self.aktif.clear()

    def proses(self, baris):
        try:
            m = json.loads(baris.decode(ENC))
        except ValueError:
            return  # abaikan data rusak
        jenis = m.get("type")
        if jenis == "hello":
            self.nama_lawan = bersihkan(m.get("name", "Lawan"), 30) or "Lawan"
            print(f"\r[+] Terhubung dengan {self.nama_lawan}\n> ", end="", flush=True)
        elif jenis == "msg":
            print(f"\r{self.nama_lawan} [{bersihkan(m.get('time', ''), 8)}]: "
                  f"{bersihkan(m.get('text', ''))}\n> ", end="", flush=True)

    # ---- loop utama: baca keyboard ----
    def jalankan(self):
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.kirim({"type": "hello", "name": self.nama_saya})
        threading.Thread(target=self.loop_terima, daemon=True).start()
        print("Ketik pesan lalu Enter. Ketik /keluar untuk berhenti.")
        try:
            while self.aktif.is_set():
                try:
                    teks = input("> ").strip()
                except EOFError:
                    break
                if not self.aktif.is_set() or teks == "/keluar":
                    break
                if teks:
                    self.kirim_pesan(teks[:500])
        except OSError as e:
            print(f"[!] Gagal mengirim pesan: {e}")
        except KeyboardInterrupt:
            pass
        finally:
            self.aktif.clear()
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()
            print("\nKoneksi ditutup.")


def mode_tunggu(port, nama):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("0.0.0.0", port))
    except OSError as e:
        sys.exit(f"[!] Port {port} tidak bisa dipakai: {e}")
    srv.listen(1)
    print(f"Menunggu lawan bicara di IP {ip_lokal()} port {port} ...")
    print("(Berikan IP di atas ke komputer satunya. Ctrl+C untuk batal.)")
    try:
        sock, alamat = srv.accept()
    except KeyboardInterrupt:
        sys.exit("\nDibatalkan.")
    finally:
        srv.close()  # versi awal: hanya dua perangkat, tidak menerima koneksi lain
    print(f"Perangkat {alamat[0]} terhubung.")
    Sesi(sock, nama).jalankan()


def mode_hubungi(ip, port, nama):
    print(f"Menghubungi {ip}:{port} ...")
    try:
        sock = socket.create_connection((ip, port), timeout=5)
    except socket.gaierror:
        sys.exit("[!] Alamat IP tidak valid.")
    except (TimeoutError, socket.timeout):
        sys.exit("[!] Waktu habis. Pastikan satu jaringan Wi-Fi/LAN dan firewall mengizinkan port ini.")
    except ConnectionRefusedError:
        sys.exit("[!] Ditolak. Pastikan komputer tujuan sudah menjalankan mode 'tunggu'.")
    except OSError as e:
        sys.exit(f"[!] Gagal terhubung: {e}")
    sock.settimeout(None)
    print("Terhubung.")
    Sesi(sock, nama).jalankan()


def main():
    p = argparse.ArgumentParser(description="BRIDGE - chat dua komputer lewat LAN")
    sub = p.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("tunggu", help="tunggu koneksi masuk")
    b = sub.add_parser("hubungi", help="hubungi komputer lain")
    b.add_argument("ip", help="alamat IP komputer tujuan, contoh 192.168.1.10")
    for x in (a, b):
        x.add_argument("--port", type=int, default=PORT_DEFAULT)
        x.add_argument("--nama", default=socket.gethostname(), help="nama kontak Anda")
    args = p.parse_args()
    nama = bersihkan(args.nama, 30) or "Pengguna"
    if args.mode == "tunggu":
        mode_tunggu(args.port, nama)
    else:
        mode_hubungi(args.ip, args.port, nama)


if __name__ == "__main__":
    main()