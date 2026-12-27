// Confirm before destructive actions (cancel booking/series, delete room).
document.addEventListener("submit", function (event) {
  var form = event.target;
  var message = form.getAttribute("data-confirm");
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

// Show/hide recurring options on the booking form.
document.addEventListener("DOMContentLoaded", function () {
  var frequency = document.getElementById("frequency");
  var options = document.getElementById("recurring-options");
  if (!frequency || !options) return;
  function toggle() {
    options.style.display = frequency.value === "none" ? "none" : "block";
  }
  frequency.addEventListener("change", toggle);
  toggle();
});
