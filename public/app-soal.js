// Auto-detect base API (lokal Live Server vs Vercel / production)
const API_BASE =
  (location.hostname === "127.0.0.1" || location.hostname === "localhost")
    ? "http://127.0.0.1:8000"
    : "";

const API_GEN_SET  = `${API_BASE}/api/generate_set`;
const API_CHECK_SET= `${API_BASE}/api/check_set`;
const API_EXPLAIN  = `${API_BASE}/api/explain`;


const SUBJECTS = {
  UTBK: [
    { value: "MIX", label: "MIX (acak semua UTBK)" },
    { value: "TPS_PU", label: "TPS - Penalaran Umum" },
    { value: "TPS_PPU", label: "TPS - Pengetahuan & Pemahaman Umum" },
    { value: "TPS_PBM", label: "TPS - Pemahaman Bacaan & Menulis" },
    { value: "TPS_PK", label: "TPS - Pengetahuan Kuantitatif" },
    { value: "LITBIN", label: "Literasi Bahasa Indonesia" },
    { value: "LITBING", label: "Literasi Bahasa Inggris" },
    { value: "PM", label: "Penalaran Matematika" }
  ],
  TKA_SAINTEK: [
    { value: "MIX", label: "MIX (acak Saintek)" },
    { value: "MAT_WAJIB", label: "Matematika (Wajib)" },
    { value: "MAT_LANJUT", label: "Matematika (Lanjutan)" },
    { value: "FISIKA", label: "Fisika" },
    { value: "KIMIA", label: "Kimia" },
    { value: "BIOLOGI", label: "Biologi" }
  ],
  TKA_SOSHUM: [
    { value: "MIX", label: "MIX (acak Soshum)" },
    { value: "EKONOMI", label: "Ekonomi" },
    { value: "GEOGRAFI", label: "Geografi" },
    { value: "SEJARAH", label: "Sejarah" },
    { value: "SOSIOLOGI", label: "Sosiologi" }
  ]
};

let questions = [];
let picks = [];
let lastDiscussToken = null;

let timerId = null;
let secondsLeft = 0;

function toast(title, msg) {
  const t = document.getElementById("toast");
  document.getElementById("toastTitle").textContent = title;
  document.getElementById("toastMsg").textContent = msg;
  t.classList.add("show");
  clearTimeout(window.__t);
  window.__t = setTimeout(() => t.classList.remove("show"), 2200);
}

function fillSubjects() {
  const exam = document.getElementById("examSelect").value;
  const track = document.getElementById("trackSelect").value;
  const sel = document.getElementById("subjectSelect");
  sel.innerHTML = "";

  let list = SUBJECTS.UTBK;
  if (exam === "TKA") list = (track === "SAINTEK") ? SUBJECTS.TKA_SAINTEK : SUBJECTS.TKA_SOSHUM;

  list.forEach(s => {
    const opt = document.createElement("option");
    opt.value = s.value;
    opt.textContent = s.label;
    sel.appendChild(opt);
  });
}

function toggleTrackUI() {
  const exam = document.getElementById("examSelect").value;
  document.getElementById("trackWrap").style.display = (exam === "TKA") ? "" : "none";
  fillSubjects();
}

// ---------------- TIMER ----------------
function showTimerBadge(text){
  const b = document.getElementById("timerBadge");
  b.style.display = "inline-block";
  b.textContent = `⏳ ${text}`;
}
function hideTimerBadge(){
  const b = document.getElementById("timerBadge");
  b.style.display = "none";
  b.textContent = "⏳ 00:00";
}
function fmtTime(sec){
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2,"0")}:${String(s).padStart(2,"0")}`;
}
function stopTimer(){
  if (timerId) clearInterval(timerId);
  timerId = null;
}
function startTimer(totalSeconds){
  secondsLeft = totalSeconds;
  showTimerBadge(fmtTime(secondsLeft));
  timerId = setInterval(() => {
    secondsLeft -= 1;
    if (secondsLeft <= 0) {
      showTimerBadge("00:00");
      stopTimer();
      toast("⏰ Waktu habis", "Jawaban dikumpulkan otomatis.");
      submitAnswers();
      return;
    }
    showTimerBadge(fmtTime(secondsLeft));
  }, 1000);
}

// ---------------- GENERATE PRACTICE ----------------
async function generatePractice() {
  document.getElementById("resultBox").innerHTML = "";
  document.getElementById("questionList").innerHTML = "Loading...";
  document.getElementById("btnSubmit").style.display = "none";
  document.getElementById("btnChat").style.display = "none";
  document.getElementById("chatPanel").style.display = "none";
  document.getElementById("chatLog").innerHTML = "";
  lastDiscussToken = null;

  stopTimer();
  hideTimerBadge();

  const exam = document.getElementById("examSelect").value;
  const track = document.getElementById("trackSelect").value;
  const subject = document.getElementById("subjectSelect").value;

  const n = Number(document.getElementById("countSelect").value || "10");
  const minutes = Number(document.getElementById("timeSelect").value || "0");

  try {
    const res = await fetch(API_GEN_SET, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exam, track, subject, level: 1.5, n })
    });
    if (!res.ok) throw new Error("generate_set failed");
    const data = await res.json();

    questions = data.questions;
    picks = Array(questions.length).fill(null);

    renderQuestions();
    document.getElementById("btnSubmit").style.display = "inline-flex";
    toast("✅ Berhasil", `${n} soal dibuat. Silakan jawab semua.`);

    if (minutes > 0) startTimer(minutes * 60);
    else hideTimerBadge();
  } catch (e) {
    console.error(e);
    document.getElementById("questionList").innerHTML = "";
    toast("Error", "Gagal generate soal. Pastikan backend jalan & CORS ok.");
  }
}

function renderQuestions() {
  const list = document.getElementById("questionList");
  list.innerHTML = "";

  questions.forEach((q, i) => {
    const card = document.createElement("div");
    card.className = "card";
    card.style.marginTop = "12px";

    card.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
        <b>Q${i + 1} <span class="pill">${q.subject}</span> <span class="pill">${q.kategori}</span></b>
      </div>
      <div style="margin-top:10px; font-weight:900; white-space:pre-wrap;">${q.teks}</div>
      <div id="choices-${i}" style="margin-top:10px;"></div>
    `;

    const wrap = card.querySelector(`#choices-${i}`);
    q.opsi.forEach((opt, j) => {
      const row = document.createElement("label");
      row.className = "choice";
      row.innerHTML = `
        <input type="radio" name="q${i}">
        <div><b>${"ABCD"[j]}.</b> ${opt}</div>
      `;
      row.onclick = () => { picks[i] = j; };
      wrap.appendChild(row);
    });

    list.appendChild(card);
  });
}

async function submitAnswers() {
  const idxEmpty = picks.findIndex(x => x === null);
  if (idxEmpty !== -1) {
    toast("⚠️ Belum lengkap", `Soal nomor ${idxEmpty + 1} belum dijawab.`);
    return;
  }

  try {
    const payload = {
      answers: questions.map((q, i) => ({ token: q.token, answer: picks[i] }))
    };

    const res = await fetch(API_CHECK_SET, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error("check_set failed");
    const data = await res.json();

    stopTimer();
    hideTimerBadge();

    localStorage.setItem("attempt", String(Number(localStorage.getItem("attempt") || "0") + 1));
    localStorage.setItem("lastScore", `${data.score}/${data.total}`);

    renderResult(data);
    toast("🎉 Selesai", `Skor ${data.score}/${data.total}`);
  } catch (e) {
    console.error(e);
    toast("Error", "Gagal cek jawaban.");
  }
}

function renderResult(data) {
  const box = document.getElementById("resultBox");
  box.innerHTML = `
    <div class="card" style="box-shadow:none;">
      <b style="font-size:16px;">🎉 Hasil: ${data.score}/${data.total}</b>
      <div style="color:var(--muted); font-weight:800; margin-top:6px;">
        Klik salah satu hasil Q untuk memilih soal yang dibahas di chat.
      </div>
    </div>
  `;

  lastDiscussToken = questions[0]?.token || null;
  document.getElementById("btnChat").style.display = "inline-flex";

  data.results.forEach((r, i) => {
    const q = questions[i];
    const icon = r.correct ? "✅" : "❌";

    const detail = document.createElement("div");
    detail.className = "card";
    detail.style.marginTop = "10px";
    detail.style.boxShadow = "none";
    detail.style.cursor = "pointer";
    detail.title = "Klik untuk pilih soal ini sebagai bahan chat";

    detail.innerHTML = `
      <b>${icon} Q${i + 1} · <span class="pill">${q.subject}</span> <span class="pill">${r.kategori || q.kategori}</span></b>
      <div style="margin-top:8px; font-weight:900; white-space:pre-wrap;">${q.teks}</div>
      <div style="margin-top:8px; color:var(--muted); font-weight:900;">
        Jawaban kamu: <b>${"ABCD"[picks[i]]}</b> · Kunci: <b>${"ABCD"[r.correct_index]}</b>
      </div>
      <div style="margin-top:10px;"><span class="pill">Pembahasan</span></div>
      <pre style="margin-top:8px;">${r.pembahasan}</pre>
      <div style="margin-top:8px; color:var(--muted); font-weight:800;">
        Konsep: <b>${(r.konsep || []).join(", ") || "-"}</b>
      </div>
    `;

    detail.addEventListener("click", () => {
      lastDiscussToken = q.token;
      toast("💬 Chat", `Soal Q${i + 1} dipilih untuk dibahas.`);
    });

    box.appendChild(detail);
  });
}

// ---------------- CHAT ----------------
function addBubble(role, text) {
  const log = document.getElementById("chatLog");
  const b = document.createElement("div");
  b.style.maxWidth = "85%";
  b.style.padding = "10px 12px";
  b.style.borderRadius = "14px";
  b.style.whiteSpace = "pre-wrap";
  b.style.fontWeight = "800";

  if (role === "user") {
    b.style.marginLeft = "auto";
    b.style.background = "rgba(124,106,237,.12)";
    b.style.border = "1px solid rgba(124,106,237,.25)";
  } else {
    b.style.marginRight = "auto";
    b.style.background = "#fff";
    b.style.border = "1px solid var(--line)";
  }
  b.textContent = text;
  log.appendChild(b);
  log.scrollTop = log.scrollHeight;
}

async function sendChat() {
  const input = document.getElementById("chatInput");
  const q = (input.value || "").trim();
  if (!q) return;

  if (!lastDiscussToken) {
    toast("Chat", "Belum ada soal untuk dibahas. Submit dulu hasilnya.");
    return;
  }

  addBubble("user", q);
  input.value = "";

  try {
    const res = await fetch(API_EXPLAIN, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: lastDiscussToken, question: q })
    });
    if (!res.ok) throw new Error("explain failed");
    const data = await res.json();
    addBubble("bot", data.answer);
  } catch (e) {
    console.error(e);
    addBubble("bot", "Maaf, gagal mengambil penjelasan dari server.");
  }
}

// INIT
document.getElementById("examSelect").addEventListener("change", toggleTrackUI);
document.getElementById("trackSelect").addEventListener("change", fillSubjects);

document.getElementById("btnGenerate").addEventListener("click", generatePractice);
document.getElementById("btnSubmit").addEventListener("click", submitAnswers);

document.getElementById("btnChat").addEventListener("click", () => {
  const panel = document.getElementById("chatPanel");
  panel.style.display = (panel.style.display === "none" || !panel.style.display) ? "block" : "none";
});

document.getElementById("chatSend").addEventListener("click", sendChat);
document.getElementById("chatInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendChat();
});

toggleTrackUI();
