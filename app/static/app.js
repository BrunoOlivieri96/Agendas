(function () {
  const dateInput = document.getElementById("date");
  const slotsContainer = document.getElementById("slots");
  const startTimeInput = document.getElementById("start_time");
  const contactFields = document.getElementById("contact-fields");
  const barberSlug = slotsContainer.dataset.barberSlug;

  function renderSlots(slots) {
    slotsContainer.innerHTML = "";
    startTimeInput.value = "";
    contactFields.classList.add("hidden");

    if (!slots.length) {
      const p = document.createElement("p");
      p.className = "col-span-3 text-sm text-gray-500";
      p.textContent = "No hay horarios disponibles ese día.";
      slotsContainer.appendChild(p);
      return;
    }

    const AVAILABLE_CLASSES = ["border-gray-900", "bg-white", "text-gray-900", "hover:bg-gray-900", "hover:text-white"];
    const UNAVAILABLE_CLASSES = ["border-gray-200", "bg-gray-100", "text-gray-400", "cursor-not-allowed", "line-through"];
    const SELECTED_CLASSES = ["bg-gray-900", "text-white", "border-gray-900"];

    slots.forEach((slot) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = slot.label;
      btn.className = "rounded-lg border py-2 text-sm font-medium transition-colors";

      if (!slot.available) {
        btn.disabled = true;
        btn.classList.add(...UNAVAILABLE_CLASSES);
        slotsContainer.appendChild(btn);
        return;
      }

      btn.classList.add(...AVAILABLE_CLASSES);
      btn.addEventListener("click", () => {
        Array.from(slotsContainer.children).forEach((el) => {
          el.classList.remove(...SELECTED_CLASSES);
          if (!el.disabled) el.classList.add(...AVAILABLE_CLASSES);
        });
        btn.classList.remove(...AVAILABLE_CLASSES);
        btn.classList.add(...SELECTED_CLASSES);
        startTimeInput.value = slot.value;
        contactFields.classList.remove("hidden");
      });
      slotsContainer.appendChild(btn);
    });
  }

  async function loadSlots() {
    if (!dateInput.value) return;
    slotsContainer.innerHTML = '<p class="col-span-3 text-sm text-gray-500">Cargando horarios...</p>';
    contactFields.classList.add("hidden");
    startTimeInput.value = "";
    try {
      const res = await fetch(`/api/availability/${barberSlug}?date=${dateInput.value}`);
      const data = await res.json();
      renderSlots(data.slots || []);
    } catch (err) {
      slotsContainer.innerHTML =
        '<p class="col-span-3 text-sm font-semibold text-gray-900">⚠ No pudimos cargar los horarios. Probá de nuevo.</p>';
    }
  }

  dateInput.addEventListener("change", loadSlots);
  loadSlots();
})();
