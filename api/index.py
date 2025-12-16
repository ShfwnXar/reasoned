from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Dict, Callable, Tuple, Optional
import random
import sympy as sp
import os, json, base64, hmac, hashlib, time

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SECRET = os.environ.get("REASONED_SECRET", "DEV_ONLY_CHANGE_ME")

# ---------------- TOKEN (HMAC) ----------------
def b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("utf-8").rstrip("=")

def b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * ((4 - len(s) % 4) % 4))

def sign(payload: bytes) -> str:
    return b64e(hmac.new(SECRET.encode("utf-8"), payload, hashlib.sha256).digest())

def make_token(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return f"{b64e(raw)}.{sign(raw)}"

def read_token(token: str) -> dict:
    try:
        p, sig = token.split(".", 1)
        raw = b64d(p)
        if not hmac.compare_digest(sign(raw), sig):
            raise ValueError("bad signature")
        return json.loads(raw.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid token")

# ---------------- MODELS ----------------
class GenSetReq(BaseModel):
    exam: str = Field(default="UTBK", description="UTBK | TKA")
    track: str = Field(default="SAINTEK", description="TKA only: SAINTEK | SOSHUM")
    subject: str = Field(default="MIX", description="MIX or subject code")
    level: float = Field(default=1.5, ge=1.0, le=3.0)
    n: int = Field(default=10, ge=1, le=50)
    seed: Optional[int] = None

class AnswerItem(BaseModel):
    token: str
    answer: int = Field(ge=0, le=3)

class CheckSetReq(BaseModel):
    answers: List[AnswerItem]

class ExplainReq(BaseModel):
    token: str
    question: str

# ---------------- SUBJECT CODES ----------------
UTBK_SUBJECTS = ["TPS_PU", "TPS_PPU", "TPS_PBM", "TPS_PK", "LITBIN", "LITBING", "PM"]
TKA_SAINTEK = ["MAT_WAJIB", "MAT_LANJUT", "FISIKA", "KIMIA", "BIOLOGI"]
TKA_SOSHUM  = ["EKONOMI", "GEOGRAFI", "SEJARAH", "SOSIOLOGI"]

# ---------------- HELPERS ----------------
def clamp_level(level: float) -> float:
    return max(1.0, min(3.0, float(level)))

def lvl_bucket(level: float) -> int:
    if level < 1.67: return 1
    if level < 2.67: return 2
    return 3

def pack(kategori: str, teks: str, opsi: List[str], kunci: int, pembahasan: str, konsep: List[str]):
    return {
        "kategori": kategori,
        "teks": teks,
        "opsi": [str(x) for x in opsi],
        "kunci": int(kunci),
        "pembahasan": pembahasan,
        "konsep": konsep
    }

def wchoice(items: List[Tuple[Callable[[float], dict], int]]) -> Callable[[float], dict]:
    total = sum(w for _, w in items)
    r = random.randint(1, total)
    acc = 0
    for fn, w in items:
        acc += w
        if r <= acc:
            return fn
    return items[-1][0]

def allowed_subjects(exam: str, track: str) -> List[str]:
    if exam.upper() == "UTBK":
        return UTBK_SUBJECTS
    return TKA_SAINTEK if track.upper() == "SAINTEK" else TKA_SOSHUM

# =========================================================
# BANK: ORIGINAL READING (AMAN)
# =========================================================
READING_ID = [
    {
        "title": "Transportasi Publik",
        "text": (
            "Kota yang meningkatkan kualitas transportasi publik sering mengalami penurunan kemacetan. "
            "Namun, perubahan perilaku warga tidak terjadi seketika. Dibutuhkan konsistensi layanan, "
            "integrasi rute, dan informasi yang mudah diakses agar warga bersedia beralih dari kendaraan pribadi."
        )
    },
    {
        "title": "Belajar Efektif",
        "text": (
            "Belajar yang efektif tidak hanya bergantung pada durasi, tetapi juga strategi. "
            "Mengulang materi dengan jeda waktu, menguji diri sendiri, dan merangkum dengan kata-kata sendiri "
            "membantu pemahaman lebih dalam dibanding sekadar membaca berulang."
        )
    },
    {
        "title": "Sampah Plastik",
        "text": (
            "Pengurangan sampah plastik dapat dilakukan dengan membatasi penggunaan plastik sekali pakai dan meningkatkan daur ulang. "
            "Meski demikian, tanpa perubahan kebiasaan konsumsi, kebijakan daur ulang saja sering tidak cukup menurunkan volume sampah secara signifikan."
        )
    },
]

VOCAB = {
    "antonim": [
        ("abstrak", ["konkret", "mutlak", "teoretis", "subjektif"], 0),
        ("stabil", ["labil", "normal", "baik", "tenang"], 0),
        ("optimis", ["pesimis", "realistis", "obyektif", "sabar"], 0),
        ("langka", ["melimpah", "jarang", "terbatas", "sedikit"], 0),
    ],
    "sinonim": [
        ("cermat", ["teliti", "ceroboh", "keras", "lambat"], 0),
        ("efisien", ["hemat", "boros", "kacau", "tajam"], 0),
        ("akurat", ["tepat", "kabur", "lemah", "acuh"], 0),
        ("ringkas", ["singkat", "panjang", "rumit", "kasar"], 0),
    ],
    "analogi": [
        ("Dokter : Rumah Sakit = Guru : ...", ["Pasar", "Sekolah", "Terminal", "Kantor Pos"], 1),
        ("Buku : Membaca = Musik : ...", ["Menulis", "Mendengar", "Menggambar", "Berjalan"], 1),
        ("Petani : Sawah = Nelayan : ...", ["Hutan", "Laut", "Gudang", "Gunung"], 1),
        ("Arsitek : Bangunan = Sutradara : ...", ["Panggung", "Film", "Lagu", "Lukisan"], 1),
    ],
    "kalimat_efektif": [
        ("Kalimat manakah yang paling efektif?",
         ["Saya sangat sekali setuju", "Saya setuju sekali", "Saya setuju", "Saya amat sangat setuju"], 2,
         "Kalimat efektif menghindari kata mubazir/berlebihan."),
        ("Kalimat yang benar secara ejaan adalah ...",
         ["di ambil", "diperbarui", "di perbarui", "diPerbarui"], 1,
         "Kata berimbuhan ditulis serangkai: diperbarui."),
    ]
}

# =========================================================
# UTBK GENERATORS
# =========================================================
def gen_tps_pu(level: float):
    bank = [
        ("Jika semua A adalah B dan sebagian B adalah C, apakah semua A adalah C?",
         ["Benar", "Salah", "Tidak tentu", "Tergantung"], 2,
         "Tidak tentu: sebagian B yang C belum tentu termasuk A.",
         ["logika himpunan", "silogisme"]),
        ("Jika (P→Q) dan (Q→R), apakah (P→R)?",
         ["Benar (Transitif)", "Salah", "Kadang benar", "Tidak tentu"], 0,
         "Hukum silogisme: P→Q dan Q→R maka P→R.",
         ["implikasi", "transitif"]),
        ("Kontraposisi dari 'Jika saya belajar maka saya lulus' adalah…",
         ["Jika lulus maka belajar", "Jika tidak belajar maka tidak lulus", "Jika tidak lulus maka tidak belajar", "Tidak belajar dan tidak lulus"], 2,
         "Kontraposisi P→Q adalah ¬Q→¬P.",
         ["kontraposisi"]),
        ("Negasi dari pernyataan 'Semua siswa hadir' adalah…",
         ["Semua siswa tidak hadir", "Sebagian siswa hadir", "Ada siswa yang tidak hadir", "Tidak ada siswa hadir"], 2,
         "Negasi 'Semua' (∀) menjadi 'Ada yang tidak' (∃).",
         ["negasi kuantor"]),
    ]
    teks, opsi, kunci, pemb, konsep = random.choice(bank)
    return pack("TPS-PU", teks, opsi, kunci, pemb, konsep)

def gen_tps_ppu(level: float):
    mode = random.choice(["sinonim", "antonim", "analogi", "efektif"])
    if mode in ("sinonim", "antonim"):
        kata, opsi, kunci = random.choice(VOCAB[mode])
        teks = f"Pilih {mode} dari kata '{kata}'."
        pemb = f"{mode.title()} '{kata}' adalah '{opsi[kunci]}'."
        return pack("TPS-PPU", teks, opsi, kunci, pemb, [mode, "kosakata"])

    if mode == "analogi":
        teks, opsi, kunci = random.choice(VOCAB["analogi"])
        pemb = "Analogi menekankan kesetaraan relasi pasangan kata."
        return pack("TPS-PPU", teks, opsi, kunci, pemb, ["analogi"])

    teks, opsi, kunci, pemb = random.choice(VOCAB["kalimat_efektif"])
    return pack("TPS-PPU", teks, opsi, kunci, pemb, ["kalimat efektif", "ejaan"])

def gen_reading(kind: str, passage: dict):
    title, text = passage["title"], passage["text"]

    if kind == "ide_pokok":
        correct = "Gagasan utama bacaan menekankan faktor utama yang membuat perubahan efektif."
        wrongs = [
            "Bacaan memaparkan daftar angka statistik lengkap.",
            "Bacaan berisi sejarah panjang topik sejak awal.",
            "Bacaan berisi langkah teknis detail tanpa alasan."
        ]
        opsi = [correct] + wrongs
        random.shuffle(opsi)
        kunci = opsi.index(correct)
        teks = f"Bacaan: {title}\n\n{text}\n\nPertanyaan: Apa ide pokok bacaan tersebut?"
        pemb = "Ide pokok adalah inti yang paling mewakili keseluruhan bacaan."
        return teks, opsi, kunci, pemb

    if kind == "simpulan":
        correct = "Perubahan efektif membutuhkan konsistensi dan dukungan kebiasaan, bukan hanya satu langkah."
        wrongs = [
            "Hasil selalu instan setelah kebijakan dibuat.",
            "Informasi bagi masyarakat tidak diperlukan.",
            "Teknologi selalu cukup tanpa perilaku pengguna."
        ]
        opsi = [correct] + wrongs
        random.shuffle(opsi)
        kunci = opsi.index(correct)
        teks = f"Bacaan: {title}\n\n{text}\n\nPertanyaan: Simpulan yang paling tepat adalah…"
        pemb = "Simpulan harus sesuai isi bacaan dan tidak menambah klaim baru."
        return teks, opsi, kunci, pemb

    correct = "Namun"
    wrongs = ["Karena", "Sehingga", "Misalnya"]
    opsi = [correct] + wrongs
    random.shuffle(opsi)
    kunci = opsi.index(correct)
    teks = f"Bacaan: {title}\n\n{text}\n\nPertanyaan: Kata penghubung yang menandai pertentangan umumnya adalah…"
    pemb = "Kata 'Namun' menandai pertentangan atau kontras."
    return teks, opsi, kunci, pemb

def gen_tps_pbm(level: float):
    p = random.choice(READING_ID)
    kind = random.choice(["ide_pokok", "simpulan", "rujukan"])
    teks, opsi, kunci, pemb = gen_reading(kind, p)
    return pack("TPS-PBM", teks, opsi, kunci, pemb, ["membaca", kind])

def gen_litbin(level: float):
    p = random.choice(READING_ID)
    kind = random.choice(["ide_pokok", "simpulan"])
    teks, opsi, kunci, pemb = gen_reading(kind, p)
    return pack("LITBIN", teks, opsi, kunci, pemb, ["literasi", kind])

def gen_litbing(level: float):
    passage = {
        "title": "Habits and Progress",
        "text": (
            "Small habits often produce meaningful progress over time. However, results are rarely immediate. "
            "Consistency, feedback, and realistic goals help people maintain new routines and avoid giving up too early."
        )
    }
    kind = random.choice(["ide_pokok", "simpulan"])
    teks, opsi, kunci, pemb = gen_reading(kind, passage)
    return pack("LITBING", teks, opsi, kunci, pemb, ["english reading", kind])

def gen_tps_pk(level: float):
    b = lvl_bucket(level)
    mode = random.choice(["deret", "persen", "linear"])

    if mode == "deret":
        a = random.randint(2, 10)
        d = random.randint(2, 5 + b)
        n = random.randint(5, 7 + b)
        suku = [a + i * d for i in range(n - 1)]
        jawab = a + (n - 1) * d
        opsi = [jawab, jawab + d, jawab - d, jawab + 2 * d]
        random.shuffle(opsi)
        teks = f"Tentukan suku ke-{n} dari deret: {', '.join(map(str, suku))}, ..."
        pemb = f"U_n = a+(n-1)d = {a}+({n}-1)*{d} = {jawab}"
        return pack("TPS-PK", teks, list(map(str, opsi)), opsi.index(jawab), pemb, ["deret aritmetika"])

    if mode == "persen":
        harga = random.randint(50, 200) * 1000
        diskon = random.choice([10, 15, 20, 25, 30])
        bayar = harga * (100 - diskon) // 100
        opsi = [bayar, bayar + 5000, bayar - 5000, bayar + 10000]
        random.shuffle(opsi)
        teks = f"Barang seharga Rp{harga:,} diskon {diskon}%. Harga bayar adalah…"
        pemb = f"Bayar = {harga}*(100-{diskon})/100 = {bayar}"
        return pack("TPS-PK", teks, [f"Rp{x:,}" for x in opsi], opsi.index(bayar), pemb, ["persen", "diskon"])

    a = random.randint(2, 9)
    b0 = random.randint(1, 15)
    c = random.randint(10, 50)
    x = sp.Symbol("x")
    sol = sp.solve(sp.Eq(a * x + b0, c))[0]
    opsi = [sol, sol + 1, sol - 1, sol + 2]
    random.shuffle(opsi)
    teks = f"Selesaikan: {a}x + {b0} = {c}"
    pemb = f"{a}x = {c-b0} → x = ({c-b0})/{a} = {sp.nsimplify(sol)}"
    return pack("TPS-PK", teks, [str(o) for o in opsi], opsi.index(sol), pemb, ["persamaan linear"])

def gen_pm(level: float):
    b = lvl_bucket(level)
    mode = random.choice(["rasio", "fungsi", "peluang"])

    if mode == "rasio":
        a = random.randint(2, 8)
        c = random.randint(2, 8)
        k = random.randint(2, 6 + b)
        teks = f"Perbandingan A:B = {a}:{c}. Jika A={a*k}, maka B=…"
        jawab = c * k
        opsi = [jawab, jawab + c, jawab - c, jawab + 2 * c]
        random.shuffle(opsi)
        pemb = f"Faktor pengali k={k} → B=c*k={c}*{k}={jawab}"
        return pack("PM", teks, list(map(str, opsi)), opsi.index(jawab), pemb, ["rasio"])

    if mode == "fungsi":
        m = random.randint(2, 5 + b)
        n = random.randint(1, 7)
        x0 = random.randint(1, 5)
        y = m * x0 + n
        opsi = [y, y + m, y - m, y + 2]
        random.shuffle(opsi)
        teks = f"Diketahui f(x)={m}x+{n}. Nilai f({x0}) adalah…"
        pemb = f"f({x0}) = {m}*{x0}+{n} = {y}"
        return pack("PM", teks, list(map(str, opsi)), opsi.index(y), pemb, ["fungsi"])

    total = random.choice([6, 8, 10, 12])
    baik = random.randint(1, total - 1)
    correct = f"{baik}/{total}"
    wrongs = [f"{total}/{baik}", f"{baik}/{total+2}", f"{baik+1}/{total}"]
    opsi = [correct] + wrongs
    random.shuffle(opsi)
    teks = f"Dalam kotak ada {total} bola, {baik} merah. Peluang ambil merah adalah…"
    pemb = "Peluang = kejadian yang diinginkan / total kejadian."
    return pack("PM", teks, opsi, opsi.index(correct), pemb, ["peluang"])

# =========================================================
# TKA GENERATORS
# =========================================================
def gen_mat(level: float, advanced: bool):
    b = lvl_bucket(level)
    x = sp.Symbol("x")

    if not advanced:
        mode = random.choice(["linear", "kuadrat"])
        if mode == "linear":
            a = random.randint(2, 9)
            b0 = random.randint(1, 15)
            c = random.randint(10, 50)
            sol = sp.solve(sp.Eq(a * x + b0, c))[0]
            opsi = [sol, sol + 1, sol - 1, sol + a]
            random.shuffle(opsi)
            teks = f"Selesaikan: {a}x + {b0} = {c}"
            pemb = f"x = ({c}-{b0})/{a} = {sp.nsimplify(sol)}"
            return pack("TKA-MAT", teks, [str(o) for o in opsi], opsi.index(sol), pemb, ["linear"])

        r1 = random.randint(1, 4 + b)
        r2 = random.randint(r1 + 1, 6 + b)
        koef = -(r1 + r2)
        konst = r1 * r2
        teks = f"Salah satu akar x^2 + ({koef})x + {konst} = 0 adalah…"
        jawab = r1
        opsi = [jawab, r2, jawab + 1, r2 - 1]
        random.shuffle(opsi)
        pemb = f"(x-{r1})(x-{r2})=0 → x={r1} atau x={r2}"
        return pack("TKA-MAT", teks, [str(o) for o in opsi], opsi.index(jawab), pemb, ["kuadrat"])

    a1 = random.randint(1, 6 + b); b1 = random.randint(1, 6 + b)
    a2 = random.randint(1, 6 + b); b2 = random.randint(1, 6 + b)
    x0 = random.randint(1, 8); y0 = random.randint(1, 8)
    c1 = a1*x0 + b1*y0
    c2 = a2*x0 + b2*y0
    teks = f"Diketahui:\n{a1}x + {b1}y = {c1}\n{a2}x + {b2}y = {c2}\nNilai x adalah…"
    opsi = [x0, x0 + 1, x0 - 1, x0 + 2]
    random.shuffle(opsi)
    pemb = "Selesaikan SPLDV (eliminasi/substitusi) untuk memperoleh x."
    return pack("TKA-MAT-LANJUT", teks, [str(o) for o in opsi], opsi.index(x0), pemb, ["SPLDV"])

def gen_fisika(level: float):
    mode = random.choice(["v", "f", "ep"])
    if mode == "v":
        s = random.randint(20, 200); t = random.randint(2, 20)
        v = s / t
        opsi = [v, v + 1, v - 1, v + 2]
        random.shuffle(opsi)
        return pack("TKA-FISIKA",
                    f"Benda menempuh {s} m dalam {t} s. Kelajuan rata-rata (m/s) adalah…",
                    [str(o) for o in opsi], opsi.index(v),
                    "v = s/t", ["GLB"])
    if mode == "f":
        m = random.randint(2, 10); a = random.randint(2, 10)
        F = m * a
        opsi = [F, F + m, F - m, F + 2*m]
        random.shuffle(opsi)
        return pack("TKA-FISIKA",
                    f"Gaya pada massa {m} kg percepatan {a} m/s² adalah… (N)",
                    [str(o) for o in opsi], opsi.index(F),
                    "F = m·a", ["Hukum Newton II"])
    m = random.randint(1, 10); h = random.randint(2, 20); g = 10
    Ep = m * g * h
    opsi = [Ep, Ep + 10, Ep - 10, Ep + 20]
    random.shuffle(opsi)
    return pack("TKA-FISIKA",
                f"Energi potensial massa {m} kg tinggi {h} m (g=10) adalah… (J)",
                [str(o) for o in opsi], opsi.index(Ep),
                "Ep = m·g·h", ["energi potensial"])

def gen_kimia(level: float):
    mode = random.choice(["mol", "M"])
    if mode == "mol":
        m = random.randint(10, 120)
        Mr = random.choice([18, 44, 58, 60, 98])
        n = round(m / Mr, 2)
        opsi = [n, round(n+0.1,2), round(max(n-0.1,0),2), round(n+0.2,2)]
        random.shuffle(opsi)
        return pack("TKA-KIMIA",
                    f"Jumlah mol untuk massa {m} g dengan Mr {Mr} adalah…",
                    [str(o) for o in opsi], opsi.index(n),
                    "n = m/Mr", ["mol"])
    V = random.choice([0.2, 0.25, 0.5, 1.0])
    n = random.choice([0.1, 0.2, 0.5, 1.0])
    M = round(n / V, 2)
    opsi = [M, round(M+0.5,2), round(max(M-0.5,0),2), round(M+1.0,2)]
    random.shuffle(opsi)
    return pack("TKA-KIMIA",
                f"Molaritas larutan (n={n} mol, V={V} L) adalah…",
                [str(o) for o in opsi], opsi.index(M),
                "M = n/V", ["molaritas"])

def gen_biologi(level: float):
    bank = [
        ("Organel tempat respirasi sel adalah…",
         ["Mitokondria", "Ribosom", "Lisosom", "Kloroplas"], 0,
         "Mitokondria menghasilkan ATP.", ["organel"]),
        ("Urutan organisasi kehidupan kecil→besar adalah…",
         ["Sel–Jaringan–Organ–Sistem organ", "Organ–Sel–Jaringan–Sistem organ", "Jaringan–Sel–Organ–Sistem organ", "Sel–Organ–Jaringan–Sistem organ"], 0,
         "Urutan: sel → jaringan → organ → sistem organ.", ["organisasi kehidupan"]),
        ("Fotosintesis terjadi di…",
         ["Kloroplas", "Nukleus", "Ribosom", "Vakuola"], 0,
         "Kloroplas mengandung klorofil.", ["fotosintesis"]),
    ]
    teks, opsi, kunci, pemb, konsep = random.choice(bank)
    return pack("TKA-BIOLOGI", teks, opsi, kunci, pemb, konsep)

def gen_ekonomi(level: float):
    bank = [
        ("Permintaan barang cenderung naik ketika…",
         ["Harga naik", "Harga turun", "Pendapatan turun", "Biaya produksi naik"], 1,
         "Hukum permintaan: harga turun → permintaan naik.", ["permintaan"]),
        ("Inflasi adalah…",
         ["Kenaikan harga umum terus-menerus", "Penurunan nilai tukar sesaat", "Kenaikan gaji pegawai", "Penurunan produksi pabrik"], 0,
         "Inflasi: kenaikan tingkat harga umum berkelanjutan.", ["inflasi"]),
        ("Contoh kebutuhan sekunder adalah…",
         ["Makan pokok", "Pakaian dasar", "Air minum", "Televisi"], 3,
         "Sekunder: pelengkap.", ["kebutuhan"]),
    ]
    teks, opsi, kunci, pemb, konsep = random.choice(bank)
    return pack("TKA-EKONOMI", teks, opsi, kunci, pemb, konsep)

def gen_geografi(level: float):
    bank = [
        ("Pelapukan karena perubahan suhu termasuk…",
         ["Kimia", "Biologi", "Fisik", "Organik"], 2,
         "Perubahan suhu memecah batuan tanpa reaksi kimia.", ["pelapukan"]),
        ("Garis pembagi bumi utara-selatan adalah…",
         ["Meridian", "Khatulistiwa", "Bujur 0°", "Tropis Cancer"], 1,
         "Khatulistiwa membagi utara-selatan.", ["peta"]),
        ("Urbanisasi adalah…",
         ["Perpindahan desa ke kota", "Perpindahan kota ke desa", "Kelahiran di kota", "Perluasan hutan"], 0,
         "Urbanisasi: migrasi ke kota.", ["demografi"]),
    ]
    teks, opsi, kunci, pemb, konsep = random.choice(bank)
    return pack("TKA-GEOGRAFI", teks, opsi, kunci, pemb, konsep)

def gen_sejarah(level: float):
    bank = [
        ("Sumber sejarah primer adalah…",
         ["Buku pelajaran", "Catatan harian pelaku", "Artikel opini", "Ringkasan blog"], 1,
         "Primer: berasal langsung dari masa/peristiwa.", ["sumber sejarah"]),
        ("Kronologi berarti…",
         ["Urutan waktu peristiwa", "Hubungan sebab-akibat", "Penafsiran penulis", "Perbandingan budaya"], 0,
         "Kronologi = urutan berdasarkan waktu.", ["kronologi"]),
        ("Tujuan proklamasi kemerdekaan adalah…",
         ["Pengakuan internasional", "Menyatakan berdirinya negara merdeka", "Membentuk kabinet", "Menyusun UUD"], 1,
         "Proklamasi menyatakan kemerdekaan.", ["proklamasi"]),
    ]
    teks, opsi, kunci, pemb, konsep = random.choice(bank)
    return pack("TKA-SEJARAH", teks, opsi, kunci, pemb, konsep)

def gen_sosiologi(level: float):
    bank = [
        ("Sosialisasi adalah proses…",
         ["Internalisasi norma & nilai", "Mengubah iklim", "Menaikkan pajak", "Membuat undang-undang"], 0,
         "Sosialisasi: pembentukan nilai/norma pada individu.", ["sosialisasi"]),
        ("Kontrol sosial preventif contohnya…",
         ["Penyuluhan bahaya narkoba", "Hukuman penjara", "Denda tilang", "Sanksi pemecatan"], 0,
         "Preventif: mencegah sebelum terjadi.", ["kontrol sosial"]),
        ("Kelompok primer ditandai oleh…",
         ["Hubungan formal", "Ikatan emosional kuat", "Interaksi jarang", "Tujuan ekonomi saja"], 1,
         "Primer: dekat, akrab, emosional.", ["kelompok sosial"]),
    ]
    teks, opsi, kunci, pemb, konsep = random.choice(bank)
    return pack("TKA-SOSIOLOGI", teks, opsi, kunci, pemb, konsep)

# ---------------- REGISTRY ----------------
REGISTRY: Dict[str, List[Tuple[Callable[[float], dict], int]]] = {
    "TPS_PU": [(gen_tps_pu, 1)],
    "TPS_PPU": [(gen_tps_ppu, 1)],
    "TPS_PBM": [(gen_tps_pbm, 1)],
    "TPS_PK": [(gen_tps_pk, 1)],
    "LITBIN": [(gen_litbin, 1)],
    "LITBING": [(gen_litbing, 1)],
    "PM": [(gen_pm, 1)],
    "MAT_WAJIB": [(lambda lv: gen_mat(lv, advanced=False), 1)],
    "MAT_LANJUT": [(lambda lv: gen_mat(lv, advanced=True), 1)],
    "FISIKA": [(gen_fisika, 1)],
    "KIMIA": [(gen_kimia, 1)],
    "BIOLOGI": [(gen_biologi, 1)],
    "EKONOMI": [(gen_ekonomi, 1)],
    "GEOGRAFI": [(gen_geografi, 1)],
    "SEJARAH": [(gen_sejarah, 1)],
    "SOSIOLOGI": [(gen_sosiologi, 1)],
}

def generate_one(subject: str, level: float) -> dict:
    if subject not in REGISTRY:
        raise HTTPException(status_code=400, detail=f"Unknown subject: {subject}")
    fn = wchoice(REGISTRY[subject])
    return fn(level)

# ---------------- ENDPOINTS ----------------
@app.get("/api/meta")
def meta():
    return {"UTBK": UTBK_SUBJECTS, "TKA": {"SAINTEK": TKA_SAINTEK, "SOSHUM": TKA_SOSHUM}}

@app.post("/api/generate_set")
def generate_set(req: GenSetReq):
    level = clamp_level(req.level)
    if req.seed is not None:
        random.seed(int(req.seed))

    exam = req.exam.upper()
    track = req.track.upper()
    subjects = allowed_subjects(exam, track)

    picked = []
    if req.subject == "MIX":
        picked = [random.choice(subjects) for _ in range(req.n)]
    else:
        if req.subject not in subjects:
            raise HTTPException(status_code=400, detail="Subject not allowed for this exam/track")
        picked = [req.subject] * req.n

    out = []
    for sub in picked:
        q = generate_one(sub, level)
        token = make_token({
            "kunci": q["kunci"],
            "pembahasan": q["pembahasan"],
            "konsep": q["konsep"],
            "kategori": q["kategori"],
            "subject": sub,
            "exp": int(time.time()) + 60 * 30
        })
        out.append({
            "subject": sub,
            "kategori": q["kategori"],
            "teks": q["teks"],
            "opsi": q["opsi"],
            "token": token
        })

    return {"exam": exam, "track": track, "n": req.n, "questions": out}

@app.post("/api/check_set")
def check_set(req: CheckSetReq):
    results = []
    score = 0

    for item in req.answers:
        data = read_token(item.token)
        if time.time() > data.get("exp", 0):
            raise HTTPException(status_code=400, detail="Token expired")

        kunci = int(data["kunci"])
        correct = int(item.answer) == kunci
        score += 1 if correct else 0

        results.append({
            "correct": correct,
            "correct_index": kunci,
            "pembahasan": data.get("pembahasan", ""),
            "konsep": data.get("konsep", []),
            "kategori": data.get("kategori", ""),
            "subject": data.get("subject", "")
        })

    return {"score": score, "total": len(results), "results": results}

@app.post("/api/explain")
def explain(req: ExplainReq):
    data = read_token(req.token)
    if time.time() > data.get("exp", 0):
        raise HTTPException(status_code=400, detail="Token expired")

    q = (req.question or "").strip().lower()
    pemb = data.get("pembahasan", "")
    konsep = data.get("konsep", [])
    kategori = data.get("kategori", "")
    subject = data.get("subject", "")

    if any(k in q for k in ["konsep", "materi", "topik"]):
        return {"answer": f"Kategori: {kategori} ({subject})\nKonsep: {', '.join(konsep) if konsep else '-'}"}

    if any(k in q for k in ["rumus", "formula", "pakai rumus apa"]):
        low = pemb.lower()
        hint = "Gunakan rumus sesuai konsep pada pembahasan."
        if "u_n" in low or "deret" in low:
            hint = "Rumus deret aritmetika: Uₙ = a + (n−1)d."
        elif "f = m" in low or "m·a" in low:
            hint = "Hukum II Newton: F = m·a."
        elif "m = n/v" in low or "molaritas" in low:
            hint = "Molaritas: M = n / V."
        elif "ep =" in low:
            hint = "Energi potensial: Ep = m·g·h."
        return {"answer": f"{hint}\n\nPembahasan ringkas:\n{pemb}"}

    if any(k in q for k in ["langkah", "step", "cara", "gimana", "jelasin langkah"]):
        lines = [ln.strip() for ln in pemb.split("\n") if ln.strip()]
        bullets = "\n".join([f"- {ln}" for ln in lines[:10]]) if lines else pemb
        return {"answer": f"Langkah ringkas:\n{bullets}"}

    if any(k in q for k in ["kenapa", "mengapa", "alasan", "why"]):
        return {"answer": f"Alasannya sesuai pembahasan:\n{pemb}"}

    if any(k in q for k in ["kunci", "jawaban", "opsi benar"]):
        kunci = int(data.get("kunci", 0))
        return {"answer": f"Jawaban benar: opsi {['A','B','C','D'][kunci]}."}

    return {"answer": f"Aku bisa bantu jelasin rumus/langkah/konsep. Pembahasan soal ini:\n{pemb}"}
