"use strict";
// Nurse-station sign-in. The password goes only to this gateway's /api/login.
const root = document.documentElement;
const byId = id => document.getElementById(id);

function clock() {
    const now = new Date(), hour = now.getHours();
    root.dataset.phase = hour < 6 || hour >= 22 ? "night" : hour < 9 ? "morning" : hour < 18 ? "day" : "evening";
    byId("clock").textContent = now.toTimeString().slice(0, 5);
}
clock();
setInterval(clock, 1000);

const form = byId("loginForm"), error = byId("error"), button = byId("signin");
byId("user").focus();

form.addEventListener("submit", async event => {
    event.preventDefault();
    const user = byId("user").value.trim(), password = byId("password").value;
    error.hidden = true;
    if (!user || !password) {
        error.textContent = "Enter your user ID and password.";
        error.hidden = false;
        return;
    }
    button.disabled = true;
    try {
        const response = await fetch("/api/login", {
            method: "POST", cache: "no-store", credentials: "same-origin",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({user, password})
        });
        if (response.ok) {
            location.replace("/");
            return;
        }
        const body = await response.json().catch(() => ({}));
        error.textContent = body.error || "Sign-in failed.";
    } catch {
        error.textContent = "The monitoring gateway is unreachable.";
    }
    byId("password").value = "";
    error.hidden = false;
    button.disabled = false;
    byId("password").focus();
});
