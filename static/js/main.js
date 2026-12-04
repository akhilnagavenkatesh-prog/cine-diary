// Auth Tab Switching
document.querySelectorAll(".tab-btn, .switch-link").forEach((el) => {
  el.addEventListener("click", (e) => {
    e.preventDefault();
    const targetId = el.getAttribute("data-target");
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-target") === targetId);
    });
    document.querySelectorAll(".auth-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === targetId);
    });
  });
});

// Send & Resend 6-Digit OTP with 5-Minute Expiry Countdown
let otpTimerInterval = null;
async function sendOTP(purpose, inputId, statusId, isReset = false) {
  const mobile = document.getElementById(inputId).value.trim();
  const statusEl = document.getElementById(statusId);
  if (!mobile) {
    statusEl.style.color = "#f87171";
    statusEl.textContent = "Please enter your 10-digit mobile number first.";
    return;
  }

  statusEl.style.color = "#facc15";
  statusEl.textContent = "Dispatching 6-digit OTP...";

  try {
    const res = await fetch("/api/otp/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mobile, purpose }),
    });
    const data = await res.json();
    if (!data.ok) {
      statusEl.style.color = "#f87171";
      statusEl.textContent = data.error || "Failed to send OTP.";
      return;
    }

    statusEl.style.color = "#4ade80";
    let remaining = data.expires_in || 300;
    clearInterval(otpTimerInterval);
    otpTimerInterval = setInterval(() => {
      remaining--;
      const mins = Math.floor(remaining / 60);
      const secs = String(remaining % 60).padStart(2, "0");
      statusEl.textContent = `${data.message} Expires in ${mins}:${secs}`;
      if (remaining <= 0) {
        clearInterval(otpTimerInterval);
        statusEl.style.color = "#f87171";
        statusEl.textContent = "OTP expired. Click Resend OTP.";
      }
    }, 1000);

    if (isReset) {
      const btn = document.getElementById("resend-otp-btn");
      if (btn) btn.textContent = "Resend OTP";
    }
  } catch (err) {
    statusEl.style.color = "#f87171";
    statusEl.textContent = "Network error while sending OTP.";
  }
}

// Modals
function openModal(id) {
  document.getElementById(id)?.classList.add("open");
}
function closeModal(id) {
  document.getElementById(id)?.classList.remove("open");
}

// TMDB Search & Autofill
async function searchTMDB() {
  const query = document.getElementById("tmdb-query").value.trim();
  const resultsBox = document.getElementById("tmdb-results");
  if (!query) return;

  resultsBox.innerHTML = "<small style='color:#a3a3a3'>Searching TMDB...</small>";
  const res = await fetch(`/api/tmdb/search?q=${encodeURIComponent(query)}`);
  const data = await res.json();

  if (!data.configured) {
    resultsBox.innerHTML = "<small style='color:#facc15'>TMDB_API_KEY not set in .env — enter movie details manually below.</small>";
    return;
  }
  if (!data.results.length) {
    resultsBox.innerHTML = "<small style='color:#a3a3a3'>No TMDB matches found.</small>";
    return;
  }

  resultsBox.innerHTML = "";
  data.results.forEach((m) => {
    const div = document.createElement("div");
    div.className = "tmdb-item";
    div.innerHTML = `<span><strong>${m.title}</strong> (${m.release_year || "N/A"})</span><span>Select →</span>`;
    div.onclick = () => selectTMDBMovie(m.tmdb_id);
    resultsBox.appendChild(div);
  });
}

async function selectTMDBMovie(tmdbId) {
  const res = await fetch(`/api/tmdb/details/${tmdbId}`);
  const d = await res.json();
  if (d.title) {
    document.getElementById("tmdb_id").value = d.tmdb_id || "";
    document.getElementById("tmdb_poster_url").value = d.poster_url || "";
    document.getElementById("movie_title").value = d.title || "";
    if (d.release_year) document.getElementById("movie_release_year").value = d.release_year;
    document.getElementById("movie_genre").value = d.genre || "";
    document.getElementById("movie_director").value = d.director || "";
    document.getElementById("movie_cast").value = d.cast_members || "";
    document.getElementById("movie_storyline").value = d.storyline || "";
    document.getElementById("tmdb-results").innerHTML = "<small style='color:#4ade80'>✓ Autofilled movie details & poster from TMDB!</small>";
  }
}