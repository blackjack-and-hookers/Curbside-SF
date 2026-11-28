if ("serviceWorker" in navigator) {
  const button = document.getElementById("saveOffline");
  const notice = document.getElementById("cacheStatus");
  navigator.serviceWorker.register("service-worker.js")
    .then(() => navigator.serviceWorker.ready)
    .then((registration) => {
      if (!button) return;
      button.hidden = false;
      button.addEventListener("click", () => {
        const channel = new MessageChannel();
        button.disabled = true;
        notice.textContent = "Saving the city map…";
        channel.port1.onmessage = ({ data }) => {
          if (data.status === "progress") {
            notice.textContent = `Saving map areas · ${data.count} of ${data.total}`;
            return;
          }
          notice.textContent = data.status === "complete"
            ? "City map saved for offline use in this browser."
            : "The download paused. Reconnect and try again to finish saving the map.";
          button.disabled = false;
          channel.port1.close();
        };
        registration.active.postMessage("save-city-map", [channel.port2]);
      });
    })
    .catch(() => {
      if (notice) notice.textContent = "Offline downloads are unavailable in this browser.";
    });
}
