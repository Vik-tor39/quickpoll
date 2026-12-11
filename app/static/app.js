// QuickPoll v1: muestra la encuesta, permite votar y lista los conteos.
// JavaScript vanilla, sin frameworks ni CDNs.

const questionEl = document.getElementById("question");
const optionsEl = document.getElementById("options");
const messageEl = document.getElementById("message");

function showMessage(text, isError) {
  messageEl.textContent = text;
  messageEl.classList.toggle("error", Boolean(isError));
}

function render(poll) {
  questionEl.textContent = poll.question;
  optionsEl.innerHTML = "";

  for (const option of poll.options) {
    const li = document.createElement("li");
    li.className = "option";

    const name = document.createElement("span");
    name.className = "option-name";
    name.textContent = option.name;

    const votes = document.createElement("span");
    votes.className = "option-votes";
    votes.textContent = option.votes + (option.votes === 1 ? " voto" : " votos");

    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Votar";
    button.addEventListener("click", () => vote(option.name, button));

    li.append(name, votes, button);
    optionsEl.appendChild(li);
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
    showMessage("Voto registrado para «" + option + "».", false);
  } catch (error) {
    showMessage("No se pudo registrar el voto (" + error.message + ")", true);
  } finally {
    button.disabled = false;
  }
}

loadPoll();
// Encuesta "en vivo": se refresca cada 5 s para ver los votos de otros usuarios.
setInterval(loadPoll, 5000);
