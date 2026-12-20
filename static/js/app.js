document.addEventListener("DOMContentLoaded", () => {
  const menuToggle = document.querySelector("[data-menu-toggle]");
  const sidebar = document.querySelector("#sidebar");
  if (menuToggle && sidebar) {
    menuToggle.addEventListener("click", () => sidebar.classList.toggle("sidebar-open"));
  }

  document.querySelectorAll(".flash-close").forEach((button) => {
    button.addEventListener("click", () => button.closest(".flash").remove());
  });

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  const today = document.querySelector("[data-today]");
  if (today) {
    today.textContent = new Intl.DateTimeFormat(undefined, {
      weekday: "short",
      month: "short",
      day: "numeric",
    }).format(new Date());
  }

  const notificationButton = document.querySelector("[data-enable-notifications]");
  if (notificationButton) {
    if (!("Notification" in window)) {
      notificationButton.textContent = "Not available";
      notificationButton.disabled = true;
    } else if (Notification.permission === "granted") {
      notificationButton.textContent = "Enabled ✓";
      notifyUpcoming();
    } else if (Notification.permission === "denied") {
      notificationButton.textContent = "Blocked in browser";
      notificationButton.disabled = true;
    }

    notificationButton.addEventListener("click", async () => {
      if (!("Notification" in window)) return;
      const permission = await Notification.requestPermission();
      notificationButton.textContent = permission === "granted" ? "Enabled ✓" : "Not enabled";
      if (permission === "granted") notifyUpcoming();
    });
  }
});

function notifyUpcoming() {
  const now = Date.now();
  document.querySelectorAll("[data-reminder-id][data-due-at]").forEach((row) => {
    const due = new Date(row.dataset.dueAt).getTime();
    if (Number.isNaN(due) || due > now + 24 * 60 * 60 * 1000) return;

    const notificationKey = `plantful-reminder-${row.dataset.reminderId}-${new Date().toDateString()}`;
    if (localStorage.getItem(notificationKey)) return;

    const plant = row.dataset.plantName;
    const task = row.dataset.reminderType;
    const timing = due < now ? "is overdue" : "is coming up";
    new Notification(`${task} reminder for ${plant}`, {
      body: `Your ${plant} ${task.toLowerCase()} ${timing}.`,
      tag: notificationKey,
    });
    localStorage.setItem(notificationKey, "shown");
  });
}
