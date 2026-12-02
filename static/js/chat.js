document.addEventListener("DOMContentLoaded", () => {
    const toggleBtn = document.getElementById("chatToggleBtn");
    const closeBtn = document.getElementById("chatCloseBtn");
    const clearBtn = document.getElementById("chatClearBtn");
    const panel = document.getElementById("chatPanel");
    const messagesBox = document.getElementById("chatMessages");
    const chatForm = document.getElementById("chatForm");
    const chatInput = document.getElementById("chatInput");
    const sendBtn = document.getElementById("chatSendBtn");

    if (!toggleBtn || !panel) return;

    let chatHistory = [];

    function appendMessage(role, text) {
        const div = document.createElement("div");
        div.className = `chat-msg ${role}`;
        div.textContent = text;
        messagesBox.appendChild(div);
        messagesBox.scrollTop = messagesBox.scrollHeight;
        return div;
    }

    async function sendMessage(text) {
        const trimmed = text.trim();
        if (!trimmed) return;

        appendMessage("user", trimmed);
        chatInput.value = "";
        sendBtn.disabled = true;

        const typingEl = appendMessage("bot", "Scanning the cosmos...");

        try {
            const res = await fetch("/api/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ message: trimmed, history: chatHistory }),
            });
            const data = await res.json();
            const reply = data.reply || "Could not get an answer right now.";

            typingEl.textContent = reply;
            chatHistory.push({ role: "user", text: trimmed });
            chatHistory.push({ role: "bot", text: reply });
        } catch (err) {
            typingEl.textContent = "Connection error. Please try again.";
        } finally {
            sendBtn.disabled = false;
            chatInput.focus();
        }
    }

    toggleBtn.addEventListener("click", () => {
        panel.hidden = !panel.hidden;
        if (!panel.hidden) chatInput.focus();
    });

    closeBtn.addEventListener("click", () => {
        panel.hidden = true;
    });

    clearBtn.addEventListener("click", () => {
        chatHistory = [];
        messagesBox.innerHTML = `<div class="chat-msg bot">Chat cleared! Ask me any astronomy question.</div>`;
    });

    chatForm.addEventListener("submit", (e) => {
        e.preventDefault();
        sendMessage(chatInput.value);
    });

    document.querySelectorAll(".chat-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
            sendMessage(chip.textContent);
        });
    });
});