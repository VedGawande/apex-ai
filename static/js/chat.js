(function () {
  "use strict";

  const SESSION_STORAGE_KEY = "assistant_chat_session_id";
  const chatMessages = document.getElementById("chat-messages");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const chatSubmit = document.getElementById("chat-submit");
  const quickPromptButtons = document.querySelectorAll(".chip-btn");

  const leadForm = document.getElementById("lead-form");
  const leadInterest = document.getElementById("lead-interest");
  const leadSubmit = document.getElementById("lead-submit");
  const leadAlert = document.getElementById("lead-alert");
  const trackCards = document.querySelectorAll(".track-card");
  const selectProgramButtons = document.querySelectorAll(".select-program-btn");
  const selectedTrackHint = document.getElementById("selected-track-hint");

  function syncSelectedCourse(courseName) {
    if (leadInterest && courseName) {
      leadInterest.value = courseName;
    }
    trackCards.forEach(function (card) {
      const isMatch = Boolean(courseName) && card.getAttribute("data-course-name") === courseName;
      card.classList.toggle("is-selected", isMatch);
      card.setAttribute("aria-pressed", String(isMatch));
    });
    if (selectedTrackHint) {
      selectedTrackHint.textContent = courseName
        ? "Selected: " + courseName
        : "Select any track below";
    }
  }

  trackCards.forEach(function (card) {
    card.addEventListener("click", function () {
      const courseName = card.getAttribute("data-course-name") || "";
      syncSelectedCourse(courseName);
    });
  });

  selectProgramButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const courseName = btn.getAttribute("data-course-name") || "";
      syncSelectedCourse(courseName);
      const formCard = document.getElementById("lead-form-card");
      if (formCard) {
        formCard.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      const nameInput = document.getElementById("lead-name");
      if (nameInput) nameInput.focus();
    });
  });

  if (leadInterest) {
    leadInterest.addEventListener("change", function () {
      syncSelectedCourse(leadInterest.value);
    });
  }

  function getSessionId() {
    let existing = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!existing) {
      if (window.crypto && typeof window.crypto.randomUUID === "function") {
        existing = window.crypto.randomUUID();
      } else {
        existing = "sess-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);
      }
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, existing);
    }
    return existing;
  }

  function appendMultilineText(container, text) {
    const lines = String(text || "").split("\n");
    lines.forEach(function (line, index) {
      if (index > 0) {
        container.appendChild(document.createElement("br"));
      }
      container.appendChild(document.createTextNode(line));
    });
  }

  function appendChatBubble(role, text, sourceLabel) {
    if (!chatMessages) return null;

    const row = document.createElement("div");
    row.className = "chat-row " + (role === "user" ? "chat-row-user" : "chat-row-bot");

    const bubble = document.createElement("div");
    bubble.className = "chat-bubble " + (role === "user" ? "chat-bubble-user" : "chat-bubble-bot");
    appendMultilineText(bubble, text);
    row.appendChild(bubble);

    if (sourceLabel) {
      const meta = document.createElement("span");
      meta.className = "chat-meta";
      meta.textContent = "Source: " + (sourceLabel === "gemini" ? "Gemini AI" : "Knowledge Base");
      row.appendChild(meta);
    }

    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return row;
  }

  function showTypingIndicator() {
    if (!chatMessages) return null;
    const row = document.createElement("div");
    row.className = "chat-row chat-row-bot";

    const bubble = document.createElement("div");
    bubble.className = "chat-bubble chat-bubble-bot typing-bubble";
    bubble.textContent = "Assistant is typing...";
    row.appendChild(bubble);

    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return row;
  }

  async function sendChatMessage(messageText) {
    const trimmed = messageText.trim();
    if (!trimmed) return;

    appendChatBubble("user", trimmed, null);
    if (chatInput) chatInput.value = "";
    if (chatSubmit) chatSubmit.disabled = true;

    const typingRow = showTypingIndicator();

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: getSessionId(),
          message: trimmed,
        }),
      });

      const data = await response.json().catch(function () {
        return {};
      });

      if (typingRow && typingRow.parentNode) {
        typingRow.parentNode.removeChild(typingRow);
      }

      if (!response.ok) {
        appendChatBubble(
          "bot",
          data.detail || "Sorry, I could not process your question right now. Please try again.",
          null
        );
        return;
      }

      appendChatBubble("bot", data.reply, data.source);
    } catch (_err) {
      if (typingRow && typingRow.parentNode) {
        typingRow.parentNode.removeChild(typingRow);
      }
      appendChatBubble(
        "bot",
        "Network error while contacting the assistant. Please check your connection and try again.",
        null
      );
    } finally {
      if (chatSubmit) chatSubmit.disabled = false;
      if (chatInput) chatInput.focus();
    }
  }

  if (chatForm) {
    chatForm.addEventListener("submit", function (event) {
      event.preventDefault();
      if (chatInput) {
        sendChatMessage(chatInput.value);
      }
    });
  }

  quickPromptButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const prompt = btn.getAttribute("data-question") || "";
      if (prompt) {
        sendChatMessage(prompt);
      }
    });
  });

  function showLeadAlert(type, message) {
    if (!leadAlert) return;
    leadAlert.textContent = message;
    leadAlert.className = "alert " + (type === "success" ? "alert-success" : "alert-error");
  }

  function extractErrorMessage(payload) {
    if (!payload) return "Unable to submit your inquiry. Please check the fields and try again.";
    if (typeof payload.detail === "string") return payload.detail;
    if (Array.isArray(payload.detail) && payload.detail.length > 0) {
      return payload.detail
        .map(function (item) {
          const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : "field";
          return field + ": " + (item.msg || "invalid value");
        })
        .join(" | ");
    }
    return "Unable to submit your inquiry. Please check the fields and try again.";
  }

  if (leadForm) {
    leadForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (leadSubmit) leadSubmit.disabled = true;

      const formData = new FormData(leadForm);
      const payload = {
        name: String(formData.get("name") || "").trim(),
        email: String(formData.get("email") || "").trim(),
        phone: String(formData.get("phone") || "").trim(),
        interest: String(formData.get("interest") || "").trim(),
        message: String(formData.get("message") || "").trim(),
        website: String(formData.get("website") || "").trim(),
        source: "web_form",
      };

      try {
        const response = await fetch("/api/leads", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });

        const data = await response.json().catch(function () {
          return {};
        });

        if (!response.ok) {
          showLeadAlert("error", extractErrorMessage(data));
          return;
        }

        showLeadAlert("success", data.message || "Inquiry submitted successfully.");
        leadForm.reset();
        syncSelectedCourse("");
      } catch (_err) {
        showLeadAlert("error", "Network error while submitting the form. Please try again.");
      } finally {
        if (leadSubmit) leadSubmit.disabled = false;
      }
    });
  }
})();
