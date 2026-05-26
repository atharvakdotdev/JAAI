
const chat = document.getElementById("chat")
const input = document.getElementById("input")
const send = document.getElementById("send")
const modelSelect = document.getElementById("modelSelect")
const tokenBar = document.getElementById("tokenBar")
const tokenText = document.getElementById("tokenText")
const fileInput = document.getElementById("fileInput")
const uploadBtn = document.getElementById("uploadBtn")
const selectedFilePreview = document.getElementById("selectedFilePreview")
const selectedFileName = document.getElementById("selectedFileName")
const CHAT_TOKEN_STATE_KEY = "chatTokenUsage"
let controller = null
let generating = false
let currentChatId = null
let selectedFile = null

function updateSelectedFilePreview(file) {
    if (!selectedFilePreview || !selectedFileName) return

    if (!file) {
        selectedFilePreview.hidden = true
        selectedFileName.textContent = ""
        return
    }

    selectedFilePreview.hidden = false
    selectedFileName.textContent = file.name
}

function updateTokenUI(tokens) {
    if (!tokenBar || !tokens) return

    const total = tokens.total || 0
    const maxContext = tokens.max_context || 1
    const percent = Math.min(100, (total / maxContext) * 100)

    tokenBar.style.width = `${percent}%`
    tokenBar.setAttribute("aria-valuenow", percent.toFixed(0))

    if (tokenText) {
        tokenText.textContent = `${total} / ${maxContext}`
    }

    if (percent > 95) {
        tokenBar.classList.remove("bg-warning")
        tokenBar.classList.add("bg-danger")
    } else if (percent > 80) {
        tokenBar.classList.remove("bg-danger")
        tokenBar.classList.add("bg-warning")
    } else {
        tokenBar.classList.remove("bg-danger", "bg-warning")
    }
}

function getStoredChatTokenState() {
    try {
        return JSON.parse(sessionStorage.getItem(CHAT_TOKEN_STATE_KEY) || "{}")
    } catch (e) {
        return {}
    }
}

function getChatTokenState(chatId) {
    if (!chatId) return null
    return getStoredChatTokenState()[chatId] || null
}

function saveChatTokenState(chatId, tokens) {
    if (!chatId || !tokens) return
    const state = getStoredChatTokenState()
    const existing = state[chatId] || {}
    const total = Math.max(existing.total || 0, tokens.total || 0)
    const maxContext = tokens.max_context || existing.max_context || 1

    state[chatId] = { total, max_context: maxContext }
    sessionStorage.setItem(CHAT_TOKEN_STATE_KEY, JSON.stringify(state))
}

function resetTokenUI() {
    if (!tokenBar) return
    tokenBar.style.width = "0%"
    tokenBar.setAttribute("aria-valuenow", "0")
    if (tokenText) tokenText.textContent = "0 / 0"
}

function loadChatTokenState(chatId) {
    const state = getChatTokenState(chatId)
    if (state) {
        updateTokenUI(state)
    } else {
        resetTokenUI()
    }
}
marked.setOptions({
    highlight: function (code, lang) {
        if (lang && hljs.getLanguage(lang)) {
            return hljs.highlight(code, { language: lang }).value
        }
        return hljs.highlightAuto(code).value
    }
})
/* LOAD MODELS */
const menuBtn = document.getElementById("menu")
const sidebar = document.getElementById("sidebar")
window.addEventListener("load", () => {
    currentChatId = null
})

if (uploadBtn && fileInput) {
    uploadBtn.onclick = () => fileInput.click()
    fileInput.addEventListener("change", (e) => {
        selectedFile = e.target.files && e.target.files[0] ? e.target.files[0] : null
        updateSelectedFilePreview(selectedFile)
    })
}

menuBtn.onclick = () => {
    sidebar.classList.toggle("open")
}
const overlay = document.getElementById("overlay")


const btn = document.querySelector(".btn");
const boostBtn = document.getElementById("boostBtn");
let boost = false;

boostBtn.addEventListener("click", () => {
    boost = !boost;
    boostBtn.classList.toggle("active", boost);
});

btn.addEventListener("click", () => {
    btn.classList.toggle("active");
});
menuBtn.onclick = () => {
    sidebar.classList.toggle("open")
    overlay.classList.toggle("active")
}

overlay.onclick = () => {
    sidebar.classList.remove("open")
    overlay.classList.remove("active")
}

function isSearchLimitVisible() {
    const app = document.querySelector('.app')
    if (!app) return true
    return app.dataset.showSearchLimit !== 'false'
}

function applySearchLimitVisibility() {
    const badge = document.getElementById('searchLimit')
    if (!badge) return
    badge.style.display = isSearchLimitVisible() ? 'inline-flex' : 'none'
}

async function loadModels() {
    if (!modelSelect) return

    const [modelsRes, defaultRes] = await Promise.all([
        fetch("/models"),
        fetch("/default_model")
    ])

    const models = await modelsRes.json()
    const defaultPayload = await defaultRes.json()
    const savedDefault = defaultPayload.model || ""

    modelSelect.innerHTML = ""

    models.forEach(m => {
        const opt = document.createElement("option")
        opt.value = m
        opt.textContent = m
        modelSelect.appendChild(opt)
    })

    const preferredModel = models.includes(savedDefault) ? savedDefault : (models[0] || "")
    if (preferredModel) {
        modelSelect.value = preferredModel
    }
}

loadModels()

/* SEARCH LIMIT */

async function loadSearchLimit() {
    applySearchLimitVisibility()
    if (!isSearchLimitVisible()) {
        return
    }

    const r = await fetch("/search_limit")
    const data = await r.json()

    document.getElementById("searchLimit").textContent =
        `🔍: ${data.remaining}/${data.total}`
}
async function loadChats() {
    const res = await fetch("/chats")
    const chats = await res.json()

    const container = document.querySelector(".chat-list")

    // remove old items
    document.querySelectorAll(".history-item").forEach(e => e.remove())

    chats.forEach(chat => {
        const div = document.createElement("div")
        div.className = "history-item"
        div.dataset.chatId = chat.id

        div.innerHTML = `
    <span class="title">${chat.title}</span>
    <span class="actions">
        <button class="delete-btn" title="Delete chat">🗑️</button>
    </span>
`
        // Delete button handler
        const deleteBtn = div.querySelector(".delete-btn")
        deleteBtn.onclick = async (e) => {
            e.stopPropagation()
            if (!confirm("Delete this chat?")) return
            
            const csrfToken = document.querySelector('meta[name="csrf-token"]').content
            const res = await fetch(`/chat/${chat.id}`, {
                method: "DELETE",
                headers: {
                    "X-CSRFToken": csrfToken
                }
            })
            
            if (res.ok) {
                div.remove()
                if (currentChatId === chat.id) {
                    currentChatId = null
                    chat.innerHTML = ""
                    resetTokenUI()
                }
            } else {
                alert("Failed to delete chat")
            }
        }

        div.onclick = () => loadChat(chat.id, event)

        container.appendChild(div)
    })
}
async function loadChat(chatId, clickEvent = null) {
    currentChatId = chatId

    loadChatTokenState(chatId)

    chat.innerHTML = "" // clear UI

    const res = await fetch(`/chat/${chatId}`)
    const messages = await res.json()

    messages.forEach(m => {
        if (m.role === "user") {
            createMessage(m.content, "user")
        } else {
            createMessage(m.content, "ai")
        }
    })
    document.querySelectorAll(".history-item").forEach(el => {
        el.classList.remove("active")
    })

    if (clickEvent && clickEvent.target) {
        clickEvent.target.classList.add("active")
    } else {
        // Find the element by data attribute
        const activeEl = document.querySelector(`.history-item[data-chat-id="${chatId}"]`)
        if (activeEl) activeEl.classList.add("active")
    }

    scrollBottom()
}
window.addEventListener("load", () => {
    applySearchLimitVisibility()
    loadChats()
})
document.querySelector(".new-chat").onclick = () => {
    currentChatId = null
    chat.innerHTML = ""
    resetTokenUI()
}
loadSearchLimit()

/* MESSAGE */

function createMessage(text, type, attachment = null) {

    const wrap = document.createElement("div")
    wrap.className = "message-wrapper"

    const msg = document.createElement("div")
    msg.className = "message " + type

    if (type === "ai") {
        msg.classList.add("markdown-body")
        msg.innerHTML = marked.parse(text)
    } else {
        if (attachment) {
            const attachmentBox = document.createElement("div")
            attachmentBox.className = "message-attachment"

            const icon = document.createElement("span")
            icon.className = "message-attachment-icon"
            icon.textContent = "📎"

            const name = document.createElement("span")
            name.className = "message-attachment-name"
            name.textContent = attachment.name

            attachmentBox.append(icon, name)
            msg.appendChild(attachmentBox)
        }

        const textNode = document.createElement("div")
        textNode.textContent = text
        msg.appendChild(textNode)
    }

    wrap.appendChild(msg)
    chat.appendChild(wrap)

    return msg
}

/* TYPING */

function typingIndicator() {

    const wrap = document.createElement("div")
    wrap.className = "message ai typing"

    wrap.innerHTML = `
<div class="dot"></div>
<div class="dot"></div>
<div class="dot"></div>
`

    chat.appendChild(wrap)

    return wrap
}

/* SCROLL */

function shouldScroll() {
    return chat.scrollHeight - chat.scrollTop - chat.clientHeight < 120
}

function scrollBottom() {
    chat.scrollTop = chat.scrollHeight
}

/* SEND PROMPT */

async function sendPrompt() {

    if (generating) {
        controller.abort()
        generating = false
        send.textContent = "Send"
        send.classList.remove("stop")
        return
    }

    let prompt = input.value.trim()
    if (!prompt && !selectedFile) return
    if (!prompt && selectedFile) {
        prompt = "Please answer using the attached file content."
    }

    const attachment = selectedFile ? { name: selectedFile.name } : null
    createMessage(prompt, "user", attachment)
    input.value = ""

    const typing = typingIndicator()
    if (shouldScroll()) scrollBottom()

    send.textContent = "Stop"
    send.classList.add("stop")

    generating = true
    controller = new AbortController()

    const useSearch = document.getElementById("webSearch").checked
    const thinkSelect = document.getElementById("thinkSelect")
    const think = thinkSelect ? thinkSelect.value : "off"
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content
    const validLevels = ["off", "low", "medium", "high"]

    if (!prompt && !selectedFile) return
    if (!prompt && selectedFile) {
        prompt = "Please answer using the attached file content."
    }

    let requestInit = {
        method: "POST",
        headers: {
            "X-CSRFToken": csrfToken
        },
        signal: controller.signal
    }

    if (selectedFile) {
        const form = new FormData()
        form.append("prompt", prompt)
        form.append("model", modelSelect.value)
        form.append("search", useSearch)
        form.append("think", validLevels.includes(think) ? think : "off")
        form.append("chat_id", currentChatId || "")
        form.append("boost", boost)
        form.append("file", selectedFile)
        requestInit.body = form
    } else {
        requestInit.headers["Content-Type"] = "application/json"
        requestInit.body = JSON.stringify({
            prompt,
            model: modelSelect.value,
            search: useSearch,
            think: validLevels.includes(think) ? think : "off",
            chat_id: currentChatId,
            boost: boost
        })
    }

    let res
    try {
        res = await fetch("/generate", requestInit)
    } catch (e) {
        typing.remove()
        createMessage("Request failed.", "ai")
        generating = false
        return
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder()

    typing.remove()

    /* AI MESSAGE */
    const ai = createMessage("", "ai")


    /* THINKING STATE */
    let thinkingText = ""
    let responseText = ""
    let thinkingBox = null
    let thinkingContent = null
    let searchResultsRendered = false;

    let buffer = ""

    while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split("\n")
        buffer = lines.pop()

        for (const line of lines) {
            if (!line.trim()) continue

            let msg
            try {
                msg = JSON.parse(line)
            } catch {
                continue
            }
            if (msg.type === "meta") {
                currentChatId = msg.chat_id
            }
            /* THINKING */
            if (msg.type === "thinking") {
                if (!thinkingBox) {
                    thinkingBox = document.createElement("details")
                    thinkingBox.className = "thinking-box message ai"
                    thinkingBox.innerHTML = `
        <summary>Thinking</summary>
        <div class="thinking-content"></div>`
                    thinkingContent = thinkingBox.querySelector(".thinking-content")
                    const wrapper = document.createElement("div")
                    wrapper.className = "message-wrapper"
                    wrapper.appendChild(thinkingBox)
                    chat.insertBefore(wrapper, chat.lastElementChild)
                }

                // Render search results if present and not already rendered
                if (msg.search_results && Array.isArray(msg.search_results) && !searchResultsRendered) {
                    searchResultsRendered = true;
                    if (thinkingContent) {
                        thinkingContent.innerHTML =
                            '<div class="thinking-search-results">' +
                            msg.search_results.map(r =>
                                `<div class="thinking-result">
                                    <a href="${r.link}" target="_blank">${r.title}</a><br>
                                    <span class="thinking-snippet">${r.snippet}</span>
                                </div>`
                            ).join("") +
                            '</div>';
                    }
                }

                if (msg.data) {
                    thinkingText += msg.data
                    if (thinkingContent && !msg.search_results) {
                        // Only update text if not rendering search results
                        thinkingContent.textContent = thinkingText
                    }
                }
            }

            /* RESPONSE */
            if (msg.type === "response") {
                responseText += msg.data
                ai.innerHTML = marked.parse(responseText)
                ai.querySelectorAll("pre code").forEach(block => {
                    hljs.highlightElement(block)
                })
                if (msg.tokens) {
                    updateTokenUI(msg.tokens)
                    saveChatTokenState(currentChatId, msg.tokens)
                }
            }
        }
        if (shouldScroll()) scrollBottom()
    }

    /* CLEANUP */

    if (thinkingBox && !thinkingText.trim()) {
        thinkingBox.remove()
    }

    if (useSearch) {
        await loadSearchLimit()
    }

    selectedFile = null
    updateSelectedFilePreview(null)
    if (fileInput) {
        fileInput.value = ""
    }

    send.textContent = "Send"
    send.classList.remove("stop")
    generating = false
    loadChats()
}
/* ENTER TO SEND */

input.addEventListener("keydown", e => {

    if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault()
        sendPrompt()
    }

})

send.onclick = sendPrompt

/* AUTO RESIZE */

input.addEventListener("input", () => {
    input.style.height = "auto"
    input.style.height = input.scrollHeight + "px"
})

const moreBtn = document.getElementById("moreChips")
const allChips = document.getElementById("allChips")

// expand/collapse chips
if (moreBtn && allChips) {
    moreBtn.onclick = () => {
        const isOpen = allChips.style.display === "flex"

        allChips.style.display = isOpen ? "none" : "flex"
        moreBtn.textContent = isOpen ? "+" : "−"
    }
}

// chip click behavior (FAST LIKE YOU WANT)
document.querySelectorAll(".chip").forEach(chip => {
    chip.addEventListener("click", (e) => {

        // ignore + button
        if (chip.id === "moreChips") return

        input.value = chip.textContent + ": "
        input.focus()
    })
})
