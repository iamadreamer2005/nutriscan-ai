/* Profile settings: load, validate-lite, save, consent and account deletion. */
(function () {
  "use strict";
  const UI = window.NutriScan;

  function splitList(value) {
    return value
      .split(",")
      .map(function (item) { return item.trim(); })
      .filter(Boolean);
  }

  function fillForm(profile, user) {
    document.getElementById("p-name").value = profile.name || user.name || "";
    document.getElementById("p-email").value = profile.email || user.email || "";
    document.getElementById("p-age-group").value = profile.age_group || "";
    document.getElementById("p-age").value = profile.age || "";
    document.getElementById("p-height").value = profile.height_cm || "";
    document.getElementById("p-activity").value = profile.activity_level || "";
    document.getElementById("p-diet").value = profile.dietary_preference || "";
    document.getElementById("p-allergies").value = (profile.allergies || []).join(", ");

    const goals = document.getElementById("p-goals");
    Array.prototype.forEach.call(goals.options, function (option) {
      option.selected = (profile.nutrition_goals || []).indexOf(option.value) !== -1;
    });

    const consent = Boolean(profile.health_data_consent);
    document.getElementById("p-consent").checked = consent;
    const conditions = document.getElementById("p-conditions");
    conditions.value = (profile.health_conditions || []).join(", ");
    conditions.disabled = !consent;
  }

  function selectedGoals() {
    const goals = document.getElementById("p-goals");
    return Array.prototype.filter.call(goals.options, function (option) { return option.selected; })
      .map(function (option) { return option.value; });
  }

  function payload() {
    const ageValue = document.getElementById("p-age").value.trim();
    const heightValue = document.getElementById("p-height").value.trim();
    const data = {
      name: document.getElementById("p-name").value.trim() || null,
      age: ageValue === "" ? null : Number(ageValue),
      age_group: document.getElementById("p-age-group").value || null,
      height_cm: heightValue === "" ? null : Number(heightValue),
      activity_level: document.getElementById("p-activity").value || null,
      dietary_preference: document.getElementById("p-diet").value || null,
      allergies: splitList(document.getElementById("p-allergies").value),
      nutrition_goals: selectedGoals(),
      health_data_consent: document.getElementById("p-consent").checked,
      health_conditions: splitList(document.getElementById("p-conditions").value),
    };
    if (!data.health_data_consent) data.health_conditions = [];
    return data;
  }

  async function save(event) {
    event.preventDefault();
    const button = document.getElementById("save-profile");
    const alertBox = document.getElementById("profile-alert");
    UI.setBusy(button, true, "Saving…");
    alertBox.innerHTML = "";
    try {
      const body = await UI.api("/api/profile", {
        method: "PUT",
        body: JSON.stringify(payload()),
      });
      UI.toast("Profile saved.");
      fillForm(body.profile, UI.state.user || {});
      if (body.profile.health_data_consent) {
        alertBox.innerHTML = '<div class="alert alert-success">Your profile was saved, including your consented health information.</div>';
      }
    } catch (error) {
      alertBox.innerHTML = '<div class="alert alert-danger"><strong>Could not save</strong>' + UI.escapeHtml(error.message) + "</div>";
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      UI.setBusy(button, false);
    }
  }

  async function deleteAccount() {
    const confirmed = await UI.confirmDialog({
      title: "Delete your account?",
      message: "This removes your profile, preferences and all saved scans. This cannot be undone.",
      confirmLabel: "Delete account",
      danger: true,
    });
    if (!confirmed) return;

    const second = await UI.confirmDialog({
      title: "Are you absolutely sure?",
      message: "Your analysis history will be permanently deleted and cannot be recovered.",
      confirmLabel: "Yes, delete everything",
      danger: true,
    });
    if (!second) return;

    const button = document.getElementById("delete-account");
    UI.setBusy(button, true, "Deleting…");
    try {
      const body = await UI.api("/api/account", { method: "DELETE" });
      UI.clearLocalData();
      UI.toast(body.note || "Account data deleted.");
      if (UI.state.supabase) {
        try { await UI.state.supabase.auth.signOut(); } catch (_) {}
      }
      setTimeout(function () { window.location.href = "/index.html"; }, 1200);
    } catch (error) {
      UI.setBusy(button, false);
      UI.toast(error.message, "error");
    }
  }

  (async function init() {
    try {
      const user = await UI.bootProtectedPage("profile");
      if (!user) return;

      document.getElementById("p-consent").addEventListener("change", function () {
        document.getElementById("p-conditions").disabled = !this.checked;
        if (!this.checked) document.getElementById("p-conditions").value = "";
      });
      document.getElementById("profile-form").addEventListener("submit", save);
      document.getElementById("delete-account").addEventListener("click", deleteAccount);

      try {
        const body = await UI.api("/api/profile");
        fillForm(body.profile, user);
      } catch (error) {
        document.getElementById("profile-alert").innerHTML =
          '<div class="alert alert-warning">Could not load your profile. You can still edit and save it. ' +
          UI.escapeHtml(error.message) + "</div>";
        fillForm({}, user);
      }
    } catch (error) {
      UI.toast(error.message || "Could not load profile.", "error");
    }
  })();
})();
