import { api } from "./api.js";
import { saveRunner, runnerToken } from "./auth.js";
import { $, bindForm, toast } from "./ui.js";
if (runnerToken()) location.replace("runner-app.html");
function tab(reg) {
  $("#login").classList.toggle("hidden", reg); $("#login").classList.toggle("grid", !reg);
  $("#reg").classList.toggle("hidden", !reg); $("#reg").classList.toggle("grid", reg);
  for (const [id, on] of [["#t-login", !reg], ["#t-reg", reg]]) { $(id).setAttribute("aria-selected", on); }
}
$("#t-login").onclick = () => tab(false); $("#t-reg").onclick = () => tab(true);
const enter = (r) => { saveRunner(r); location.href = "runner-app.html"; };
const idInput = $("#reg [name=aadhaar_number]");
idInput.addEventListener("input", () => { idInput.value = idInput.value.replace(/\D/g, "").slice(0, 12); $("#aerr").classList.add("hidden"); });
bindForm($("#login"), async (f) => enter(await api.runnerLogin({ runner_phone: f.get("runner_phone").trim(), password: f.get("password") })));
bindForm($("#reg"), async (f) => {
  const id = (f.get("aadhaar_number") || "").trim();
  if (!/^\d{12}$/.test(id)) { $("#aerr").classList.remove("hidden"); idInput.focus(); return; }
  const phone = f.get("runner_phone").trim();
  await api.runnerRegister({ runner_name: f.get("runner_name").trim(), runner_phone: phone, aadhaar_number: id, password: f.get("password") });
  toast("Account created. Logging you in…");
  enter(await api.runnerLogin({ runner_phone: phone, password: f.get("password") }));
});
