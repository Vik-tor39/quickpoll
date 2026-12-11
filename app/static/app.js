// QuickPoll v2: encuesta con gráfico de barras, porcentajes y total de votos.
// JavaScript vanilla, sin frameworks ni CDNs.
//
// El total y los porcentajes se calculan AQUÍ y no en la API: así el formato de
// /api/poll es el mismo en v1 y v2, y durante el canary (pods v1 y v2 detrás del
// mismo Service) cualquier página funciona con la respuesta de cualquier pod.

const questionEl = document.getElementById("question");
const optionsEl = document.getElementById("options");
const totalEl = document.getElementById("total");
const messageEl = document.getElementById("message");

function showMessage(text, isError) {
  messageEl.textContent = text;
  messageEl.classList.toggle("error", Boolean(isError));
}

function votesText(n) {
  return n + (n === 1 ? " voto" : " votos");
}

function render(poll) {
  questionEl.textContent = poll.question;
  optionsEl.innerHTML = "";

  const total = poll.options.reduce((sum, option) => sum + option.votes, 0);

  for (const option of poll.options) {
    const percent = total === 0 ? 0 : Math.round((option.votes * 100) / total);

    const li = document.createElement("li");
    li.className = "option";

    const name = document.createElement("span");
    name.className = "option-name";
    name.textContent = option.name;

    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Votar";
    button.addEventListener("click", () => vote(option.name, button));

    // Barra horizontal: el ancho del relleno es el porcentaje.
    const bar = document.createElement("div");
    bar.className = "bar";
    const fill = document.createElement("div");
    fill.className = "bar-fill";
    fill.style.width = percent + "%";
    const label = document.createElement("span");
    label.className = "bar-label";
    label.textContent = percent + "% · " + votesText(option.votes);
    bar.append(fill, label);

    li.append(name, button, bar);
    optionsEl.appendChild(li);
  }

  // Una página v1 que reciba este script durante el canary no tiene #total.
  if (totalEl) {
    totalEl.textContent = "Total: " + votesText(total);
  }
}

async function loadPoll() {
  try {
    const response = await fetch("/api/poll");
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    render(await response.json());
  } catch (error) {
    showMessage("No se pudo cargar la encuesta (" + error.message + ")", true);
  }
}

async function vote(option, button) {
  button.disabled = true;
  try {
    const response = await fetch("/api/vote?option=" + encodeURIComponent(option), {
      method: "POST",
    });
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    render(await response.json());
    showMessage("¡Gracias por votar!", false);
  } catch (error) {
    showMessage("No se pudo registrar el voto (" + error.message + ")", true);
  } finally {
    button.disabled = false;
  }
}

loadPoll();
// Encuesta "en vivo": se refresca cada 5 s para ver los votos de otros usuarios.
setInterval(loadPoll, 5000);
