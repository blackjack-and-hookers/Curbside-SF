"use strict";
const $ = (id) => document.getElementById(id);
const status = (message) => {
  $("garageStatus").textContent = message;
};
const storage = new Promise((resolve, reject) => {
  const req = indexedDB.open("curbside-private-garage", 1);
  req.onupgradeneeded = () => {
    const table = req.result.createObjectStore("cars", { keyPath: "id" });
    table.createIndex("vin", "vin", { unique: true });
  };
  req.onsuccess = () => resolve(req.result);
  req.onerror = () => reject(req.error);
});
let editing = null,
  removing = null;
const channel =
  typeof BroadcastChannel === "function"
    ? new BroadcastChannel("garage-updates")
    : null;
if (channel) channel.onmessage = () => render();
async function operation(mode, action) {
  const db = await storage;
  return new Promise((resolve, reject) => {
    const tx = db.transaction("cars", mode),
      req = action(tx.objectStore("cars"));
    tx.oncomplete = () => resolve(req.result);
    tx.onabort = () => reject(tx.error || req.error);
  });
}
function clearForm() {
  editing = null;
  $("carForm").reset();
  $("vin").type = "password";
  $("showVin").textContent = "Show VIN";
  $("showVin").setAttribute("aria-pressed", "false");
  $("cancel").hidden = true;
  $("formTitle").textContent = "Add a car";
  $("save").textContent = "Save car";
  for (const id of ["plate", "vin"]) $(id).removeAttribute("aria-invalid");
}
function invalid(id, message) {
  $(id).setAttribute("aria-invalid", "true");
  $(id).focus();
  status(message);
}
$("carForm").onsubmit = async (e) => {
  e.preventDefault();
  const plate = $("plate").value.trim().toUpperCase(),
    vin = $("vin").value.trim().toUpperCase(),
    state = $("registration").value.trim().toUpperCase(),
    name = $("nickname").value.trim();
  if (!plate) {
    invalid("plate", "Enter the license plate as it appears on the car.");
    return;
  }
  if (
    !/^[A-Z0-9]+$/.test(vin) ||
    vin.length > 17 ||
    (vin.length === 17 && /[IOQ]/.test(vin))
  ) {
    invalid(
      "vin",
      "Use the letters and digits on the vehicle. A standard VIN has 17 characters and omits I, O and Q.",
    );
    return;
  }
  const id =
    editing ||
    (crypto.randomUUID?.() ??
      [...crypto.getRandomValues(new Uint8Array(16))]
        .map((n) => n.toString(16).padStart(2, "0"))
        .join(""));
  $("save").disabled = true;
  try {
    await operation("readwrite", (store) =>
      store.put({ id, plate, vin, state, name }),
    );
    clearForm();
    await render();
    channel?.postMessage("changed");
    status("Car saved in this browser.");
  } catch (err) {
    status(
      err.name === "ConstraintError"
        ? "This VIN is already saved. Choose Edit on that car."
        : "Could not save the car. Check browser storage and available space.",
    );
  } finally {
    $("save").disabled = false;
  }
};
$("showVin").onclick = () => {
  const show = $("vin").type === "password";
  $("vin").type = show ? "text" : "password";
  $("showVin").textContent = show ? "Hide VIN" : "Show VIN";
  $("showVin").setAttribute("aria-pressed", String(show));
};
$("cancel").onclick = () => {
  clearForm();
  status("");
};
function edit(car) {
  editing = car.id;
  $("nickname").value = car.name;
  $("plate").value = car.plate;
  $("vin").value = car.vin;
  $("registration").value = car.state;
  $("vin").type = "password";
  $("showVin").textContent = "Show VIN";
  $("showVin").setAttribute("aria-pressed", "false");
  $("cancel").hidden = false;
  $("formTitle").textContent = "Edit car";
  $("save").textContent = "Save changes";
  $("nickname").focus();
}
async function copy(text, what) {
  try {
    if (window.CurbsideMobile) await window.CurbsideMobile.copy(text);
    else await navigator.clipboard.writeText(text);
    status(what + " copied.");
  } catch {
    status("Clipboard unavailable. Choose Edit to select and copy the value.");
  }
}
function button(label, fn) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = label;
  b.onclick = fn;
  return b;
}
function askRemove(car) {
  removing = car;
  $("removeText").textContent =
    "Remove " + (car.name || car.plate) + " from this browser?";
  $("removeDialog").showModal();
  $("keep").focus();
}
$("keep").onclick = () => $("removeDialog").close();
$("removeDialog").onclose = () => {
  removing = null;
};
$("confirmRemove").onclick = async () => {
  const id = removing?.id;
  if (!id) return;
  try {
    await operation("readwrite", (s) => s.delete(id));
    if (editing === id) clearForm();
    $("removeDialog").close();
    await render();
    channel?.postMessage("changed");
    status("Car removed.");
  } catch {
    status("Could not remove the car. Try again.");
  }
};
async function render() {
  try {
    const cars = await operation("readonly", (s) => s.getAll());
    const rows = cars
      .sort((a, b) => (a.name || a.plate).localeCompare(b.name || b.plate))
      .map((car) => {
        const row = document.createElement("article"),
          info = document.createElement("div"),
          actions = document.createElement("div");
        row.className = "garageRow";
        actions.className = "garageActions";
        const h = document.createElement("h3"),
          p = document.createElement("p");
        h.textContent = car.name || car.plate;
        p.textContent = [
          car.state,
          car.plate,
          "VIN ending " + car.vin.slice(-5),
        ]
          .filter(Boolean)
          .join(" · ");
        info.append(h, p);
        actions.append(
          button("Copy plate", () => copy(car.plate, "Plate")),
          button("Copy VIN ending", () =>
            copy(car.vin.slice(-5), "VIN ending"),
          ),
          button("Edit", () => edit(car)),
          button("Remove", () => askRemove(car)),
        );
        row.append(info, actions);
        return row;
      });
    if (!rows.length) {
      const p = document.createElement("p");
      p.textContent = "No cars saved yet.";
      rows.push(p);
    }
    $("cars").replaceChildren(...rows);
  } catch {
    status(
      "Browser storage is unavailable. Open this page in a profile that allows local site storage.",
    );
  }
}
render();
