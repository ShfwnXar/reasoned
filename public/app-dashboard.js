window.addEventListener("DOMContentLoaded", () => {
  const attemptEl = document.getElementById("statAttempt");
  const lastEl = document.getElementById("statLast");

  if (!attemptEl || !lastEl) {
    console.error("Dashboard element missing. Pastikan ada #statAttempt dan #statLast di dashboard.html");
    return;
  }

  const attempt = Number(localStorage.getItem("attempt") || "0");
  const last = localStorage.getItem("lastScore") || "-";

  attemptEl.textContent = String(attempt);
  lastEl.textContent = last;
});
