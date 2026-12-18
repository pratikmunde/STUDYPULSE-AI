const authSection = document.getElementById("authSection");
const appWorkspace = document.getElementById("appWorkspace");
const navLinks = document.getElementById("navLinks");
const navAuth = document.getElementById("navAuth");
const userBadge = document.getElementById("userBadge");

const tabLogin = document.getElementById("tabLogin");
const tabRegister = document.getElementById("tabRegister");
const loginForm = document.getElementById("loginForm");
const registerForm = document.getElementById("registerForm");
const authMsg = document.getElementById("authMsg");
const logoutBtn = document.getElementById("logoutBtn");

const form = document.getElementById("studyForm");
const aiBtn = document.getElementById("aiBtn");
const msgBox = document.getElementById("messageBox");
const itemsList = document.getElementById("itemsList");
const aiOutput = document.getElementById("aiOutput");
const totalCount = document.getElementById("totalCount");
const completedCount = document.getElementById("completedCount");
const subjectCount = document.getElementById("subjectCount");
const searchInput = document.getElementById("searchInput");

let searchTimer = null;

function setAuthMsg(text, isError = false) {
  authMsg.textContent = text;
  authMsg.className = isError ? "msg err" : "msg ok";
}

function showMessage(text, isError = false) {
  msgBox.textContent = text;
  msgBox.className = isError ? "msg err" : "msg ok";
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function setLoggedInUI(user) {
  if (user) {
    authSection.style.display = "none";
    appWorkspace.style.display = "block";
    navLinks.style.display = "flex";
    navAuth.style.display = "flex";
    userBadge.textContent = `Hi, ${user.name}`;
    loadItems();
  } else {
    authSection.style.display = "block";
    appWorkspace.style.display = "none";
    navLinks.style.display = "none";
    navAuth.style.display = "none";
  }
}

tabLogin.addEventListener("click", () => {
  tabLogin.classList.add("active");
  tabRegister.classList.remove("active");
  loginForm.style.display = "block";
  registerForm.style.display = "none";
  setAuthMsg("");
});

tabRegister.addEventListener("click", () => {
  tabRegister.classList.add("active");
  tabLogin.classList.remove("active");
  registerForm.style.display = "block";
  loginForm.style.display = "none";
  setAuthMsg("");
});

loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  setAuthMsg("");
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("loginEmail").value.trim(),
        password: document.getElementById("loginPassword").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Login failed");
    loginForm.reset();
    setLoggedInUI(data.user);
  } catch (err) {
    setAuthMsg(err.message, true);
  }
});

registerForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  setAuthMsg("");
  try {
    const res = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("regName").value.trim(),
        email: document.getElementById("regEmail").value.trim(),
        password: document.getElementById("regPassword").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Registration failed");
    registerForm.reset();
    setLoggedInUI(data.user);
  } catch (err) {
    setAuthMsg(err.message, true);
  }
});

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  setLoggedInUI(null);
});

async function loadItems() {
  const query = encodeURIComponent(searchInput ? searchInput.value.trim() : "");
  try {
    const res = await fetch(`/api/items?search=${query}`);
    if (res.status === 401) {
      setLoggedInUI(null);
      return;
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to load items");

    totalCount.textContent = data.length;
    completedCount.textContent = data.filter((i) => i.is_completed).length;
    const uniqueSubjects = new Set(data.map((i) => i.subject.trim().toLowerCase()));
    subjectCount.textContent = uniqueSubjects.size;

    if (data.length === 0) {
      itemsList.innerHTML = `<p class="muted">No matching study sessions found. Add one above!</p>`;
      return;
    }

    itemsList.innerHTML = data
      .map(
        (item) => `
        <div class="item-card ${item.is_completed ? "completed" : ""}">
          <div>
            <strong>${escapeHtml(item.subject)} — ${escapeHtml(item.topic)}</strong>
            <div class="item-meta">Target Date: ${escapeHtml(item.study_date)} • ${item.is_completed ? "Completed" : "In Progress"}</div>
            <p>${escapeHtml(item.notes)}</p>
          </div>
          <div class="item-actions">
            <button class="btn done-btn" onclick="toggleItem(${item.id})">${item.is_completed ? "Undo" : "Mark Done"}</button>
            <button class="btn danger" onclick="deleteItem(${item.id})">Delete</button>
          </div>
        </div>
      `
      )
      .join("");
  } catch (err) {
    itemsList.innerHTML = `<p class="msg err">${escapeHtml(err.message)}</p>`;
  }
}

if (searchInput) {
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadItems, 200);
  });
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    subject: document.getElementById("subject").value.trim(),
    topic: document.getElementById("topic").value.trim(),
    study_date: document.getElementById("studyDate").value,
    notes: document.getElementById("notes").value.trim(),
  };

  try {
    const res = await fetch("/api/items", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Could not save item");

    showMessage("Study session saved to SQLite database!");
    form.reset();
    loadItems();
  } catch (err) {
    showMessage(err.message, true);
  }
});

aiBtn.addEventListener("click", async () => {
  const payload = {
    subject: document.getElementById("subject").value.trim(),
    topic: document.getElementById("topic").value.trim(),
    notes: document.getElementById("notes").value.trim(),
  };

  try {
    const res = await fetch("/api/generate-ai", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to generate AI output");

    const planHtml = data.study_plan.map((step) => `<li>${escapeHtml(step)}</li>`).join("");
    const quizHtml = data.quiz
      .map(
        (q) => `
        <div class="quiz-item">
          <div><strong>Q:</strong> ${escapeHtml(q.question)}</div>
          <div><strong>Key Answer:</strong> ${escapeHtml(q.answer)}</div>
        </div>
      `
      )
      .join("");

    aiOutput.innerHTML = `
      <p><strong>Status:</strong> ${escapeHtml(data.mode)}</p>
      <h3>Study Plan</h3>
      <ul>${planHtml}</ul>
      <h3>Practice Quiz</h3>
      ${quizHtml}
    `;
    showMessage("AI study plan and quiz generated!");
  } catch (err) {
    showMessage(err.message, true);
  }
});

async function toggleItem(id) {
  try {
    const res = await fetch(`/api/items/${id}/toggle`, { method: "PATCH" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Status update failed");
    loadItems();
  } catch (err) {
    showMessage(err.message, true);
  }
}

async function deleteItem(id) {
  try {
    const res = await fetch(`/api/items/${id}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Delete failed");
    showMessage("Study session deleted.");
    loadItems();
  } catch (err) {
    showMessage(err.message, true);
  }
}

(async function checkAuth() {
  try {
    const res = await fetch("/api/auth/status");
    const data = await res.json();
    setLoggedInUI(data.logged_in ? data.user : null);
  } catch {
    setLoggedInUI(null);
  }
})();
