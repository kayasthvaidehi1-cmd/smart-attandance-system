function toggleRollField() {
  const role = document.getElementById("regRole")?.value || "student";
  document.getElementById("regRollWrap")?.classList.toggle("hidden", role === "admin");
  document.getElementById("regDeptWrap")?.classList.toggle("hidden", role !== "admin");
}

function switchTab(tab) {
  document.getElementById("loginForm")?.classList.toggle("hidden", tab !== "login");
  document.getElementById("registerForm")?.classList.toggle("hidden", tab !== "register");
  const tLogin = document.getElementById("tabLogin");
  const tReg = document.getElementById("tabRegister");
  if (!tLogin || !tReg) return;
  const active = "tab py-2.5 rounded-xl text-sm font-bold bg-forest-300 text-forest-950 transition";
  const idle = "tab py-2.5 rounded-xl text-sm font-semibold text-forest-300/80 hover:text-forest-100 transition";
  tLogin.className = tab === "login" ? active : idle;
  tReg.className = tab === "register" ? active : idle;
  toggleRollField();
}

async function sendRegisterOtp() {
  const email = regEmail.value.trim();
  if (!email) return (msg.textContent = "Enter email first.");
  msg.textContent = "Sending OTP...";
  const res = await fetch("/api/auth/send-otp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
  const data = await res.json();
  msg.textContent = res.ok ? data.message : data.error;
}

async function handleLogin(e) {
  e.preventDefault();
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: loginEmail.value, password: loginPassword.value }),
  });
  const data = await res.json();
  if (!res.ok) return (msg.textContent = data.error);
  window.location.href = data.role === "admin" ? "/admin" : "/student";
}

async function handleRegister(e) {
  e.preventDefault();
  const role = regRole.value;
  const res = await fetch("/api/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: regName.value,
      role,
      roll_no: role === "admin" ? "" : regRoll.value,
      department: role === "admin" ? regDept.value : "",
      email: regEmail.value,
      otp: regOtp.value,
      password: regPassword.value,
    }),
  });
  const data = await res.json();
  if (res.ok) {
    msg.textContent = `Registered as ${data.role}! Switching to Login...`;
    setTimeout(() => switchTab("login"), 900);
  } else {
    msg.textContent = data.error;
  }
}

async function logout() {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/";
}

let currentReportSessionId = null;

async function createSession(e) {
  e.preventDefault();
  const res = await fetch("/api/admin/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject: subjectInput.value, ttl_minutes: Number(ttlInput.value) }),
  });
  const data = await res.json();
  if (!res.ok) return alert(data.error);
  otpBox.classList.remove("hidden");
  otpBox.innerHTML = `<strong>Session ID:</strong> ${data.session_id} · <strong>OTP:</strong> ${data.otp_code}`;
  loadAdminSessions();
}

async function loadAdminSessions() {
  const listEl = document.getElementById("sessionsList");
  if (!listEl) return;
  try {
    const res = await fetch("/api/admin/sessions");
    const data = await res.json();
    if (!res.ok) {
      listEl.textContent = data.error || "Failed to load sessions.";
      return;
    }
    const sel = document.getElementById("manualSessionSelect");
    if (sel) {
      sel.innerHTML = data.sessions.map((s) => `<option value="${s.session_id}">${s.subject}</option>`).join("");
    }
    listEl.innerHTML =
      data.sessions
        .map(
          (s) => `
      <div class="py-3 flex flex-wrap justify-between items-center gap-2">
        <div>
          <strong class="text-forest-100">${s.subject}</strong> · OTP: <code class="text-forest-300">${s.otp_code}</code> · Present: ${s.present_count}
          <span class="ml-2 text-xs px-2 py-0.5 rounded ${s.is_active ? "bg-emerald-500/20 text-emerald-300" : "bg-rose-500/20 text-rose-300"}">${s.is_active ? "Active" : "Closed"}</span>
          <div class="text-xs text-forest-300/60">${s.session_id}</div>
        </div>
        <div class="flex gap-2">
          <button onclick="loadReport('${s.session_id}')" class="px-2.5 py-1 rounded bg-forest-600/40 text-forest-100">Report</button>
          <button onclick="toggleSession('${s.session_id}', ${!s.is_active})" class="px-2.5 py-1 rounded border border-forest-400/50">${s.is_active ? "Close" : "Open"}</button>
          <button onclick="rotateOtp('${s.session_id}')" class="px-2.5 py-1 rounded border border-forest-300/50 text-forest-300">New OTP</button>
          <button onclick="deleteSession('${s.session_id}')" class="px-2.5 py-1 rounded bg-rose-600/30 text-rose-200">Delete</button>
        </div>
      </div>
    `
        )
        .join("") || "No sessions yet.";
    await loadStudents();
  } catch (err) {
    listEl.textContent = "Network error loading sessions.";
  }
}

async function toggleSession(sid, isActive) {
  await fetch(`/api/admin/sessions/${sid}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ is_active: isActive }),
  });
  loadAdminSessions();
}

async function rotateOtp(sid) {
  await fetch(`/api/admin/sessions/${sid}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rotate_otp: true, ttl_minutes: 5 }),
  });
  loadAdminSessions();
}

async function deleteSession(sid) {
  if (!confirm("Delete session and attendance?")) return;
  await fetch(`/api/admin/sessions/${sid}`, { method: "DELETE" });
  if (currentReportSessionId === sid) reportBox.innerHTML = "Deleted.";
  loadAdminSessions();
}

async function loadReport(sid) {
  currentReportSessionId = sid;
  const res = await fetch(`/api/admin/report/${sid}`);
  const data = await res.json();
  reportBox.innerHTML =
    `<p class="mb-2 text-forest-300"><strong>Present:</strong> ${data.total_present}</p>` +
    (data.records
      .map(
        (r) => `
      <div class="py-2 flex justify-between items-center border-b border-forest-600/20">
        <span><strong>${r.roll_no || "-"}</strong> ${r.student_name} · <span class="uppercase">${r.status}</span> (${r.marked_at})</span>
        <span class="flex gap-1.5">
          <button onclick="editAttendance('${r.id}', '${r.status === "present" ? "absent" : "present"}')" class="px-2 py-0.5 rounded bg-forest-600/40">Flip</button>
          <button onclick="deleteAttendance('${r.id}')" class="px-2 py-0.5 rounded bg-rose-600/30">Del</button>
        </span>
      </div>
    `
      )
      .join("") || "No records.");
}

async function adminAddAttendance(e) {
  e.preventDefault();
  const res = await fetch("/api/admin/attendance", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: manualSessionSelect.value,
      student_id: manualStudentSelect.value,
      status: manualStatus.value,
    }),
  });
  const data = await res.json();
  alert(res.ok ? "Added!" : data.error);
  if (currentReportSessionId) loadReport(currentReportSessionId);
  loadAdminSessions();
}

async function editAttendance(id, status) {
  await fetch(`/api/admin/attendance/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  if (currentReportSessionId) loadReport(currentReportSessionId);
  loadAdminSessions();
}

async function deleteAttendance(id) {
  await fetch(`/api/admin/attendance/${id}`, { method: "DELETE" });
  if (currentReportSessionId) loadReport(currentReportSessionId);
  loadAdminSessions();
}

async function loadStudents() {
  const listEl = document.getElementById("studentsList");
  if (!listEl) return;
  try {
    const res = await fetch("/api/admin/students");
    const data = await res.json();
    if (!res.ok) {
      listEl.textContent = data.error || "Failed to load students.";
      return;
    }
    const sel = document.getElementById("manualStudentSelect");
    if (sel) {
      sel.innerHTML = data.students.map((u) => `<option value="${u.id}">${u.roll_no} - ${u.name}</option>`).join("");
    }
    listEl.innerHTML =
      data.students
        .map(
          (u) => `
      <div class="py-2 flex justify-between items-center">
        <span><strong>${u.roll_no}</strong> · ${u.name} (${u.email})</span>
        <span class="flex gap-2">
          <button onclick="editStudent('${u.id}', '${u.name}', '${u.roll_no}')" class="px-2.5 py-1 rounded bg-forest-600/40">Edit</button>
          <button onclick="deleteStudent('${u.id}')" class="px-2.5 py-1 rounded bg-rose-600/30">Delete</button>
        </span>
      </div>
    `
        )
        .join("") || "No students.";
  } catch (err) {
    listEl.textContent = "Network error loading students.";
  }
}

async function editStudent(id, oldName, oldRoll) {
  const name = prompt("Name:", oldName);
  const roll_no = prompt("Roll No:", oldRoll);
  if (!name || !roll_no) return;
  await fetch(`/api/admin/students/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, roll_no }),
  });
  loadStudents();
}

async function deleteStudent(id) {
  if (!confirm("Delete student and attendance?")) return;
  await fetch(`/api/admin/students/${id}`, { method: "DELETE" });
  loadStudents();
}

async function loadStudentSummary() {
  const box = document.getElementById("summaryBox");
  if (!box) return;
  try {
    const res = await fetch("/api/student/summary");
    const data = await res.json();
    if (!res.ok) {
      box.textContent = data.error || "Failed to load summary.";
      return;
    }
    box.innerHTML = `Attended: ${data.attended} / ${data.total_sessions} (${data.percentage}%)`;
    const h = document.getElementById("historyList");
    if (h) {
      h.innerHTML =
        data.history
          .map(
            (x) => `
        <div class="py-2 flex justify-between text-forest-100">
          <span><strong>${x.subject}</strong> · <span class="uppercase text-forest-300">${x.status}</span></span>
          <span class="text-xs text-forest-300/60">${x.marked_at}</span>
        </div>
      `
          )
          .join("") || "No attendance marked yet.";
    }
  } catch (err) {
    box.textContent = "Network error loading summary.";
  }
}
function toggleForgotBox() {
  document.getElementById("forgotBox")?.classList.toggle("hidden");
}

async function sendResetOtp() {
  const email = fpEmail.value.trim();
  if (!email) return (msg.textContent = "Enter registered email first.");
  msg.textContent = "Sending reset OTP...";
  const res = await fetch("/api/auth/forgot-password/send-otp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
  const data = await res.json();
  msg.textContent = res.ok ? data.message : data.error;
}

async function resetPassword() {
  const res = await fetch("/api/auth/forgot-password/reset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email: fpEmail.value.trim(),
      otp: fpOtp.value.trim(),
      new_password: fpNewPassword.value,
    }),
  });
  const data = await res.json();
  if (res.ok) {
    msg.textContent = data.message;
    fpOtp.value = "";
    fpNewPassword.value = "";
    toggleForgotBox();
  } else {
    msg.textContent = data.error;
  }
}