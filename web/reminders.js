(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const store = "curbside-sf-parking-reminders";
  const names = { move: "Move the car", pay: "Feed the meter" };
  const format = new Intl.DateTimeFormat("en-US", {
    weekday: "short", hour: "numeric", minute: "2-digit", timeZone: "America/Los_Angeles",
  });
  const action = $("reminderKind");
  const source = $("reminderSource");
  const manual = $("reminderMinutes");
  const status = (text) => { $("reminderStatus").textContent = text; };
  let mapped;
  let preferManual = false;

  function read() {
    try {
      const entries = JSON.parse(localStorage.getItem(store) || "[]");
      return Array.isArray(entries) ? entries : [];
    } catch {
      return [];
    }
  }

  function save(entries) {
    try {
      localStorage.setItem(store, JSON.stringify(entries));
      return true;
    } catch {
      status("This browser could not save parking reminders.");
      return false;
    }
  }

  function shownDeadline() {
    const deadline = mapped?.guide.deadlines[action.value];
    const due = deadline && (mapped.start + deadline.in * 60) * 1000;
    return due > Date.now() ? due : null;
  }

  function updateChoice() {
    const due = shownDeadline();
    source.options[0].disabled = !due;
    source.value = due && !preferManual ? "mapped" : "manual";
    $("reminderTimeLabel").hidden = source.value !== "manual";
    $("reminderDeadline").textContent = due && source.value === "mapped"
      ? `${format.format(due)} Pacific · ${mapped.street}`
      : "Use the time shown on the meter or posted sign.";
  }

  function calendar(reminder) {
    const date = (time) => new Date(time).toISOString().replace(/[-:]|\.\d{3}/g, "");
    const escape = (value) => value.replace(/\\/g, "\\\\").replace(/[\r\n]+/g, "\\n").replace(/[,;]/g, "\\$&");
    const alarm = Math.floor((reminder.due - reminder.notify) / 60000);
    const title = escape(names[reminder.kind]);
    const data = [
      "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Curbside SF//Parking Reminders//EN",
      "BEGIN:VEVENT", `UID:${reminder.id}@curbside-sf`, `DTSTAMP:${date(Date.now())}`,
      `DTSTART:${date(reminder.due)}`, `SUMMARY:${title}`,
      `LOCATION:${escape(reminder.street)}`,
      "BEGIN:VALARM", `TRIGGER:${alarm > 0 ? "-" : ""}PT${alarm}M`, "ACTION:DISPLAY",
      `DESCRIPTION:${title}`, "END:VALARM", "END:VEVENT", "END:VCALENDAR", "",
    ].join("\r\n");
    const url = URL.createObjectURL(new Blob([data], { type: "text/calendar;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "curbside-parking-reminder.ics";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status("Open the calendar file, then confirm that your calendar saved the event and alert.");
  }

  function render(reminders = read()) {
    $("reminderCount").textContent = reminders.length ? `(${reminders.length})` : "";
    $("reminderList").replaceChildren(...reminders.map((reminder) => {
      const item = document.createElement("li");
      const label = document.createElement("p");
      label.textContent = `${names[reminder.kind]} by ${format.format(reminder.due)} Pacific` +
        (reminder.street ? ` · ${reminder.street}` : "") +
        (reminder.sent ? " · Alert due" : "");
      const controls = document.createElement("div");
      controls.className = "garageActions";
      const add = document.createElement("button");
      add.type = "button";
      add.textContent = "Add to calendar";
      add.onclick = () => calendar(reminder);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove";
      remove.onclick = () => {
        const remaining = read().filter((saved) => saved.id !== reminder.id);
        if (save(remaining)) {
          render(remaining);
          if ($("reminderAlert").dataset.id === reminder.id) $("reminderAlert").hidden = true;
          status("Reminder removed from this browser.");
        }
      };
      controls.append(add, remove);
      item.append(label, controls);
      return item;
    }));
  }

  async function deliver(reminder) {
    const text = `Parking reminder · ${names[reminder.kind]} by ${format.format(reminder.due)} Pacific.`;
    const alert = $("reminderAlert");
    alert.textContent = text;
    alert.dataset.id = reminder.id;
    alert.hidden = false;
    if (window.Notification?.permission !== "granted") return;
    try {
      const registration = await navigator.serviceWorker?.getRegistration();
      if (registration?.active) {
        await registration.showNotification(names[reminder.kind], { body: text, tag: reminder.id });
      } else {
        new Notification(names[reminder.kind], { body: text, tag: reminder.id });
      }
    } catch {
      // The in-page alert remains available if the device blocks system alerts.
    }
  }

  function checkDue() {
    const reminders = read();
    const due = reminders.filter((reminder) => !reminder.sent && reminder.notify <= Date.now());
    if (!due.length) return;
    for (const reminder of due) reminder.sent = true;
    if (!save(reminders)) return;
    render(reminders);
    for (const reminder of due) void deliver(reminder);
  }

  $("reminderForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const now = Date.now();
    const minutes = manual.valueAsNumber;
    if (source.value === "manual" && (!Number.isInteger(minutes) || minutes < 1 || minutes > 4320)) {
      status("Enter a whole number between 1 and 4,320 minutes.");
      manual.focus();
      return;
    }
    const due = source.value === "manual" ? now + minutes * 60000 : shownDeadline();
    if (!due) {
      updateChoice();
      status("The mapped deadline has passed. Choose a new deadline.");
      return;
    }
    const lead = Number($("reminderLead").value) * 60000;
    const entry = {
      id: crypto.randomUUID(), kind: action.value, due,
      notify: Math.max(now, due - lead), street: mapped?.street || "", sent: false,
    };
    const reminders = [...read(), entry].sort((a, b) => a.due - b.due);
    if (save(reminders)) {
      render(reminders);
      status(`Reminder saved for ${format.format(entry.notify)} Pacific.`);
      checkDue();
    }
  });
  $("enableNotifications").hidden = !window.Notification;
  $("enableNotifications").onclick = async () => {
    try {
      const permission = await Notification.requestPermission();
      status(permission === "granted"
        ? "Device notifications enabled while Curbside SF is open."
        : "Device notifications are turned off. In-page and calendar reminders are available.");
    } catch {
      status("Device notifications are unavailable. In-page and calendar reminders are available.");
    }
  };

  action.addEventListener("change", updateChoice);
  source.addEventListener("change", () => {
    preferManual = source.value === "manual";
    updateChoice();
  });
  window.CurbsideReminders = { update: (parking) => { mapped = parking; updateChoice(); } };
  window.addEventListener("storage", (event) => { if (event.key === store) render(); });
  window.addEventListener("focus", checkDue);
  document.addEventListener("visibilitychange", checkDue);
  updateChoice();
  render();
  checkDue();
  setInterval(checkDue, 10000);
})();
