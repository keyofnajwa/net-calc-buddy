"""
================================================================================
 OneCalc - Aplikasi Utilitas Jaringan Terpadu
--------------------------------------------------------------------------------
 Backend  : Python 3 + Flask
 Frontend : HTML5 + Tailwind CSS (via CDN)
 Bahasa UI: Bahasa Indonesia (WAJIB)
--------------------------------------------------------------------------------
 Modul (Fitur):
   1. CalCSplit  -> Estimasi sisa daya (dBm) fiber optik setelah splitter PON.
   2. CalCIPv4   -> Kalkulator subnet IPv4 (Network, Broadcast, Range, dsb).
   3. VLSMCalC   -> Kalkulator VLSM berantai (alokasi subnet variable length).
   4. ScriptFast -> Generator script konfigurasi multi-vendor (Cisco/MikroTik).
================================================================================
"""

import ipaddress  # Library standar Python untuk manipulasi alamat IP (v4/v6).
import math       # Digunakan untuk perhitungan logaritmik pada VLSM.
from flask import Flask, render_template, request, jsonify

# ------------------------------------------------------------------------------
# Inisialisasi objek aplikasi Flask.
# `template_folder` secara default adalah "templates" - sesuai spesifikasi.
# ------------------------------------------------------------------------------
app = Flask(__name__)


# =============================================================================
# ROUTE 0 : DASHBOARD / HALAMAN UTAMA
# =============================================================================
@app.route("/")
def dashboard():
    """Menampilkan halaman portal utama berisi 4 kartu menu fitur."""
    return render_template("dashboard.html")


# =============================================================================
# FITUR 1 : CalCSplit  -  Estimasi Redaman Fiber Optik
# =============================================================================

# Tabel median redaman splitter (dB) berdasarkan chart teknis referensi.
# Baik varian tanpa backup (1:N) maupun dengan backup (2:N) menggunakan nilai
# median yang sama karena rugi-rugi splitter simetris tidak berbeda signifikan.
SPLITTER_LOSS_TABLE = {
    "1:2":  3.40,   # median dari rentang 2.7 - 4.1 dB
    "1:4":  6.85,   # median dari rentang 5.9 - 7.8 dB
    "1:8":  9.75,   # median dari rentang 8.1 - 11.4 dB
    "1:16": 12.45,  # median dari rentang 10.5 - 14.4 dB
    "1:32": 15.90,  # median dari rentang 13.2 - 18.6 dB
    "2:2":  3.40,
    "2:4":  6.85,
    "2:8":  9.75,
    "2:16": 12.45,
    "2:32": 15.90,
}


@app.route("/calcsplit", methods=["GET", "POST"])
def calcsplit():
    """
    GET  -> render form input.
    POST -> proses perhitungan estimasi sisa daya (dBm) & kirim balik ke view.
    """
    hasil = None  # Kontainer hasil, tetap None saat GET pertama.

    if request.method == "POST":
        try:
            # -- Ambil daya sinyal awal (dBm) dalam bentuk float.
            daya_awal = float(request.form.get("daya_awal", "0").strip())

            # -- Ambil rasio splitter yang dipilih user dari dropdown.
            splitter = request.form.get("splitter", "").strip()

            # -- Validasi: rasio harus ada di tabel referensi.
            if splitter not in SPLITTER_LOSS_TABLE:
                raise ValueError("Rasio splitter yang dipilih tidak valid.")

            # -- Ambil nilai redaman splitter berdasarkan pilihan.
            loss = SPLITTER_LOSS_TABLE[splitter]

            # -- Hitung sisa daya: Sisa = Daya Awal - Redaman Splitter.
            sisa_daya = round(daya_awal - loss, 2)

            # -- Tentukan status berdasarkan ambang batas standar FTTH ONT.
            if -25.0 <= sisa_daya <= -15.0:
                status_label = "STATUS: AMAN / IDEAL (Modem Rumah Berjalan Lancar)"
                status_kelas = "bg-green-100 text-green-800 border-green-300"
            elif sisa_daya > -15.0:
                status_label = "STATUS: TERLALU TERANG (Resiko Overload Receiver pada ONT)"
                status_kelas = "bg-yellow-100 text-yellow-800 border-yellow-300"
            else:  # sisa_daya < -25.0
                status_label = "STATUS: REDUP / LOS (Resiko Tinggi Packet Loss, Lag, dan RTO)"
                status_kelas = "bg-red-100 text-red-800 border-red-300"

            # -- Bungkus hasil ke dalam dictionary untuk dikirim ke template.
            hasil = {
                "splitter": splitter,
                "loss": loss,
                "daya_awal": daya_awal,
                "sisa_daya": sisa_daya,
                "status_label": status_label,
                "status_kelas": status_kelas,
            }
        except (ValueError, TypeError) as e:
            # -- Bila terjadi kesalahan input, kirim pesan error ke UI.
            hasil = {"error": f"Input tidak valid: {e}"}

    return render_template("calcsplit.html", hasil=hasil)


# =============================================================================
# FITUR 2 : CalCIPv4  -  Kalkulator Subnet IPv4
# =============================================================================

def klasifikasi_ipv4(ip_obj: ipaddress.IPv4Address) -> str:
    """
    Menentukan kelas (A/B/C/D/E) dan status public/private (RFC 1918)
    dari objek IPv4Address. Mengembalikan string deskriptif Bahasa Indonesia.
    """
    oktet1 = int(str(ip_obj).split(".")[0])

    # -- Tentukan kelas jaringan berdasarkan oktet pertama (klasful).
    if 1 <= oktet1 <= 126:
        kelas = "Kelas A"
    elif 128 <= oktet1 <= 191:
        kelas = "Kelas B"
    elif 192 <= oktet1 <= 223:
        kelas = "Kelas C"
    elif 224 <= oktet1 <= 239:
        kelas = "Kelas D (Multicast)"
    elif 240 <= oktet1 <= 255:
        kelas = "Kelas E (Eksperimental)"
    else:
        kelas = "Kelas Khusus (Loopback / Reserved)"

    # -- Tentukan status public/private berdasarkan RFC 1918.
    if ip_obj.is_private:
        status = "IP Private (RFC 1918)"
    elif ip_obj.is_loopback:
        status = "IP Loopback"
    elif ip_obj.is_multicast:
        status = "IP Multicast"
    else:
        status = "IP Public"

    return f"{kelas} - {status}"


@app.route("/calcipv4", methods=["GET", "POST"])
def calcipv4():
    """Menghitung parameter subnet IPv4 dari input alamat + prefix."""
    hasil = None

    if request.method == "POST":
        try:
            ip_str = request.form.get("ip_address", "").strip()
            prefix = int(request.form.get("prefix", "24").strip())

            # -- Validasi rentang prefix.
            if not (1 <= prefix <= 32):
                raise ValueError("Prefix harus berada di antara /1 sampai /32.")

            # -- Bangun objek network menggunakan strict=False agar tidak error
            #    bila host bit dari IP yang diinput tidak nol.
            net = ipaddress.IPv4Network(f"{ip_str}/{prefix}", strict=False)
            ip_obj = ipaddress.IPv4Address(ip_str)

            # -- Hitung total host usable = 2^(32 - prefix) - 2. Clamp ke 0
            #    untuk kasus khusus /31 dan /32 agar tidak negatif.
            total_host = (2 ** (32 - prefix)) - 2
            if total_host < 0:
                total_host = 0

            # -- Rentang IP usable = Network+1 s.d. Broadcast-1.
            if prefix <= 30:
                first_usable = net.network_address + 1
                last_usable = net.broadcast_address - 1
                rentang = f"{first_usable} - {last_usable}"
            else:
                # /31 & /32 tidak memiliki host usable dalam skema klasik.
                rentang = "Tidak tersedia (prefix /31 atau /32)"

            hasil = {
                "network": str(net.network_address),
                "broadcast": str(net.broadcast_address),
                "netmask": str(net.netmask),
                "total_host": total_host,
                "kelas": klasifikasi_ipv4(ip_obj),
                "rentang": rentang,
                "prefix": prefix,
                "ip_input": ip_str,
            }
        except (ValueError, ipaddress.AddressValueError, ipaddress.NetmaskValueError) as e:
            hasil = {"error": f"Input tidak valid: {e}"}

    return render_template("calcipv4.html", hasil=hasil)


# =============================================================================
# FITUR 3 : VLSMCalC  -  Kalkulator VLSM Berantai
# =============================================================================

@app.route("/vlsmcalc", methods=["GET", "POST"])
def vlsmcalc():
    """
    Melakukan alokasi VLSM berdasarkan:
      - Major network (contoh 192.168.1.0/24)
      - Daftar ruangan (nama + kebutuhan host)
    Algoritme:
      1. Sort ruangan DESC berdasarkan kebutuhan host (terbesar diproses dulu).
      2. Untuk tiap ruangan, cari blok pangkat-2 minimum yang memuat host+2.
      3. Alokasikan berurutan tanpa tumpang tindih.
    """
    hasil = None

    if request.method == "POST":
        try:
            major_ip = request.form.get("major_ip", "").strip()
            major_prefix = int(request.form.get("major_prefix", "24").strip())

            # -- Ambil list nama ruangan & host (parallel array dari form).
            nama_list = request.form.getlist("nama_ruangan[]")
            host_list = request.form.getlist("jumlah_host[]")

            if not nama_list:
                raise ValueError("Minimal satu alokasi ruangan harus diisi.")

            # -- Bangun objek network major.
            major_net = ipaddress.IPv4Network(
                f"{major_ip}/{major_prefix}", strict=False
            )
            major_total = major_net.num_addresses  # jumlah alamat total.

            # -- Susun list ruangan sebagai dict + validasi angka host.
            ruangan = []
            for nama, host in zip(nama_list, host_list):
                nama = (nama or "").strip()
                if not nama:
                    continue
                jumlah = int(host)
                if jumlah < 1:
                    raise ValueError(
                        f"Kebutuhan host untuk '{nama}' harus >= 1."
                    )
                ruangan.append({"nama": nama, "host": jumlah})

            if not ruangan:
                raise ValueError("Daftar ruangan kosong.")

            # -- Sort DESC berdasarkan jumlah host (aturan VLSM klasik).
            ruangan.sort(key=lambda r: r["host"], reverse=True)

            # -- Iterator alokasi: pointer awal = network address dari major.
            current_int = int(major_net.network_address)
            major_end_int = int(major_net.broadcast_address)

            alokasi = []
            total_terpakai = 0

            for r in ruangan:
                # -- Hitung blok minimum: butuh host + 2 (network & broadcast).
                needed = r["host"] + 2
                # Bit host = ceil(log2(needed)); prefix = 32 - bit host.
                host_bits = math.ceil(math.log2(needed))
                new_prefix = 32 - host_bits
                block_size = 2 ** host_bits

                # -- Cek apakah masih muat di dalam major network.
                if current_int + block_size - 1 > major_end_int:
                    raise ValueError(
                        f"Kapasitas major network tidak cukup untuk '{r['nama']}'."
                    )

                # -- Bangun subnet baru dari alamat pointer sekarang.
                subnet = ipaddress.IPv4Network(
                    (current_int, new_prefix), strict=False
                )

                first_usable = subnet.network_address + 1
                last_usable = subnet.broadcast_address - 1

                alokasi.append({
                    "nama": r["nama"],
                    "kebutuhan": r["host"],
                    "kapasitas": block_size - 2,  # host usable
                    "prefix": new_prefix,
                    "netmask": str(subnet.netmask),
                    "network": str(subnet.network_address),
                    "range": f"{first_usable} - {last_usable}",
                    "broadcast": str(subnet.broadcast_address),
                })

                # -- Geser pointer ke alamat setelah broadcast subnet ini.
                current_int += block_size
                total_terpakai += block_size

            # -- Hitung sisa blok yang belum teralokasikan.
            sisa = major_total - total_terpakai
            if sisa > 0:
                sisa_first = ipaddress.IPv4Address(current_int)
                sisa_last = ipaddress.IPv4Address(major_end_int)
                sisa_info = {
                    "jumlah_ip": sisa,
                    "range": f"{sisa_first} - {sisa_last}",
                }
            else:
                sisa_info = {"jumlah_ip": 0, "range": "Habis Teralokasi"}

            hasil = {
                "major": f"{major_net.network_address}/{major_prefix}",
                "alokasi": alokasi,
                "sisa": sisa_info,
            }
        except (ValueError, ipaddress.AddressValueError) as e:
            hasil = {"error": f"Input tidak valid: {e}"}

    return render_template("vlsmcalc.html", hasil=hasil)


# =============================================================================
# FITUR 4 : ScriptFast  -  Generator Konfigurasi Multi-Vendor
# =============================================================================

def generate_cisco_vlan(p):
    """Bangun perintah Cisco IOS untuk konfigurasi VLAN akses."""
    return (
        f"enable\n"
        f"configure terminal\n"
        f"vlan {p['vlan_id']}\n"
        f" name {p['vlan_name']}\n"
        f" exit\n"
        f"interface {p['interface']}\n"
        f" switchport mode access\n"
        f" switchport access vlan {p['vlan_id']}\n"
        f" no shutdown\n"
        f" exit\n"
        f"end\n"
        f"write memory\n"
    )


def generate_cisco_dhcp(p):
    """Bangun perintah Cisco IOS untuk DHCP server pool."""
    # Ambil oktet awal & akhir dari rentang untuk exclude range di luar pool.
    return (
        f"enable\n"
        f"configure terminal\n"
        f"ip dhcp excluded-address {p['gateway']}\n"
        f"ip dhcp pool {p['pool_name']}\n"
        f" network {p['pool_name']} 255.255.255.0\n"
        f" default-router {p['gateway']}\n"
        f" dns-server 8.8.8.8 1.1.1.1\n"
        f" lease 7\n"
        f" exit\n"
        f"interface {p['lan_interface']}\n"
        f" ip address {p['gateway']} 255.255.255.0\n"
        f" no shutdown\n"
        f" exit\n"
        f"! Rentang IP Pool: {p['pool_start']} - {p['pool_end']}\n"
        f"end\n"
        f"write memory\n"
    )


def generate_cisco_pppoe(p):
    """Bangun perintah Cisco IOS untuk PPPoE server sederhana."""
    return (
        f"enable\n"
        f"configure terminal\n"
        f"username {p['username']} password {p['password']}\n"
        f"bba-group pppoe {p['service_name']}\n"
        f" virtual-template 1\n"
        f" exit\n"
        f"interface Virtual-Template1\n"
        f" ip address {p['local_address']} 255.255.255.0\n"
        f" peer default ip address {p['remote_address']}\n"
        f" ppp authentication chap pap\n"
        f" exit\n"
        f"end\n"
        f"write memory\n"
    )


def generate_mikrotik_vlan(p):
    """Bangun perintah RouterOS MikroTik untuk VLAN."""
    return (
        f"/interface vlan add name={p['vlan_name']} "
        f"vlan-id={p['vlan_id']} interface={p['interface']}\n"
        f"/interface bridge port add bridge=bridge1 interface={p['vlan_name']}\n"
    )


def generate_mikrotik_dhcp(p):
    """Bangun perintah RouterOS MikroTik untuk DHCP server."""
    return (
        f"/ip pool add name={p['pool_name']} "
        f"ranges={p['pool_start']}-{p['pool_end']}\n"
        f"/ip dhcp-server add name=dhcp_{p['pool_name']} "
        f"interface={p['lan_interface']} address-pool={p['pool_name']} "
        f"lease-time=1d disabled=no\n"
        f"/ip dhcp-server network add address={p['pool_start']}/24 "
        f"gateway={p['gateway']} dns-server=8.8.8.8,1.1.1.1\n"
        f"/ip address add address={p['gateway']}/24 interface={p['lan_interface']}\n"
    )


def generate_mikrotik_pppoe(p):
    """Bangun perintah RouterOS MikroTik untuk PPPoE server."""
    return (
        f"/ppp profile add name={p['service_name']} "
        f"local-address={p['local_address']} remote-address={p['remote_address']} "
        f"dns-server=8.8.8.8,1.1.1.1\n"
        f"/ppp secret add name={p['username']} password={p['password']} "
        f"service=pppoe profile={p['service_name']}\n"
        f"/interface pppoe-server server add service-name={p['service_name']} "
        f"interface=ether1 default-profile={p['service_name']} disabled=no\n"
    )


# Peta fungsi generator: (vendor, fitur) -> callable.
SCRIPT_MAP = {
    ("Cisco",    "VLAN"):  generate_cisco_vlan,
    ("Cisco",    "DHCP"):  generate_cisco_dhcp,
    ("Cisco",    "PPPoE"): generate_cisco_pppoe,
    ("MikroTik", "VLAN"):  generate_mikrotik_vlan,
    ("MikroTik", "DHCP"):  generate_mikrotik_dhcp,
    ("MikroTik", "PPPoE"): generate_mikrotik_pppoe,
}


@app.route("/scriptfast", methods=["GET", "POST"])
def scriptfast():
    """Menghasilkan script konfigurasi berdasarkan pilihan vendor & fitur."""
    hasil = None

    if request.method == "POST":
        try:
            vendor = request.form.get("vendor", "").strip()
            device = request.form.get("device_type", "").strip()  # opsional
            fitur = request.form.get("fitur", "").strip()

            # -- Kumpulkan parameter dinamis dari form.
            params = {k: (v or "").strip() for k, v in request.form.items()}

            key = (vendor, fitur)
            if key not in SCRIPT_MAP:
                raise ValueError("Kombinasi vendor & fitur tidak dikenal.")

            script = SCRIPT_MAP[key](params)

            hasil = {
                "vendor": vendor,
                "device": device,
                "fitur": fitur,
                "script": script,
            }
        except (ValueError, KeyError) as e:
            hasil = {"error": f"Input tidak valid: {e}"}

    return render_template("scriptfast.html", hasil=hasil)


# =============================================================================
# ENTRY POINT
# =============================================================================
if __name__ == "__main__":
    # host=0.0.0.0 supaya bisa diakses dari LAN. Debug ON untuk pengembangan.
    app.run(host="0.0.0.0", port=5000, debug=True)
