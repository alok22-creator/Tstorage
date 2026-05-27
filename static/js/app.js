function showToast(message, type = "info") {
    const stack = document.getElementById("toastStack");
    if (!stack) return;
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.innerHTML = `<span>${type === 'success' ? '✅' : type === 'danger' ? '❌' : 'ℹ️'}</span> ${message}`;
    stack.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(20px)';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

document.querySelectorAll(".toast").forEach((toast) => {
    setTimeout(() => toast.remove(), 5000);
});

const dropzone = document.getElementById("uploadForm");
const fileInput = document.getElementById("fileInput");
const progressBar = document.getElementById("uploadProgress");
const progressContainer = document.getElementById("progressContainer");

async function uploadFile(file) {
    if (!dropzone || !file) return;
    
    const uploadId = Math.random().toString(36).substring(2, 15);
    const formData = new FormData();
    const csrf = document.querySelector("input[name='csrf_token']")?.value || "";
    const folderId = dropzone.dataset.folderId;
    
    formData.append("file", file);
    formData.append("csrf_token", csrf);
    formData.append("upload_id", uploadId);
    if (folderId) {
        formData.append("folder_id", folderId);
    }

    const xhr = new XMLHttpRequest();
    const startTime = Date.now();
    let lastLoaded = 0;
    let lastTime = startTime;
    let pollingInterval = null;

    xhr.upload.onprogress = (event) => {
        try {
            const now = Date.now();
            const loaded = event.loaded;
            const total = event.total || 0;
            const percent = total > 0 ? Math.round((loaded / total) * 100) : 0;

            const bar = document.getElementById("progressBar");
            const percentTxt = document.getElementById("progressPercent");
            const speedTxt = document.getElementById("progressSpeed");
            const timeTxt = document.getElementById("progressTime");
            const metaTxt = document.getElementById("progressMeta");

            if (bar && total > 0) bar.style.width = `${percent}%`;
            if (percentTxt) percentTxt.innerText = total > 0 ? `${percent}%` : "---%";
            
            const loadedMB = (loaded / (1024 * 1024)).toFixed(1);
            const totalMB = (total / (1024 * 1024)).toFixed(1);
            if (metaTxt) metaTxt.innerText = total > 0 ? `${loadedMB}MB / ${totalMB}MB` : `${loadedMB}MB uploaded`;

            const timeDiff = (now - lastTime) / 1000;
            if (timeDiff >= 0.5) {
                const loadedDiff = loaded - lastLoaded;
                const bps = loadedDiff / timeDiff;
                const speed = bps > 1024 * 1024 
                    ? (bps / (1024 * 1024)).toFixed(1) + " MB/s" 
                    : (bps / 1024).toFixed(1) + " KB/s";
                
                if (speedTxt) speedTxt.innerText = bps > 0 ? speed : "0 KB/s";
                
                if (total > 0 && percent >= 100) {
                    if (timeTxt) timeTxt.innerText = "Securing to Telegram...";
                    if (speedTxt) speedTxt.innerText = "Processing...";
                    if (!pollingInterval) {
                        pollingInterval = setInterval(() => pollTelegramProgress(uploadId, startTime), 1000);
                    }
                }

                lastLoaded = loaded;
                lastTime = now;
            }
        } catch (e) {
            console.error("Progress update error:", e);
        }
    };

    xhr.open("POST", dropzone.action);

    if (progressContainer) {
        progressContainer.classList.add("active");
        progressContainer.innerHTML = `
            <div class="progress-info">
                <span id="progressName">${file.name}</span>
                <span id="progressMeta">Starting...</span>
            </div>
            <div class="meter"><span id="progressBar"></span></div>
            <div class="progress-stats">
                <span id="progressPercent">0%</span>
                <span id="progressSpeed">0 KB/s</span>
                <span id="progressTime">Initial Sync</span>
            </div>
        `;
    }

    const bar = document.getElementById("progressBar");
    const percentTxt = document.getElementById("progressPercent");
    const speedTxt = document.getElementById("progressSpeed");
    const timeTxt = document.getElementById("progressTime");
    const metaTxt = document.getElementById("progressMeta");

    window.onbeforeunload = () => "Upload in progress. Are you sure you want to leave?";

    xhr.onload = () => {
        clearInterval(pollingInterval);
        window.onbeforeunload = null;
        let payload;
        try {
            payload = JSON.parse(xhr.responseText);
        } catch (e) {
            payload = { message: "An error occurred during upload." };
        }
        
        showToast(payload.message, xhr.status < 400 ? "success" : "danger");
        if (xhr.status < 400) {
            if (metaTxt) metaTxt.innerText = "Success! Finalizing...";
            if (bar) bar.style.width = "100%";
            setTimeout(() => window.location.reload(), 1000);
        } else {
            if (progressContainer) progressContainer.classList.remove("active");
        }
    };

    xhr.onerror = () => {
        clearInterval(pollingInterval);
        window.onbeforeunload = null;
        showToast("Network error or upload failed.", "danger");
        if (progressContainer) progressContainer.classList.remove("active");
    };

    xhr.send(formData);
}

let lastTgLoaded = 0;
let lastTgTime = Date.now();

async function pollTelegramProgress(uploadId, startTime) {
    try {
        const resp = await fetch(`/upload-progress/${uploadId}`);
        const data = await resp.json();
        
        if (data.active) {
            const bar = document.getElementById("progressBar");
            const percentTxt = document.getElementById("progressPercent");
            const speedTxt = document.getElementById("progressSpeed");
            const timeTxt = document.getElementById("progressTime");
            const metaTxt = document.getElementById("progressMeta");

            if (bar) bar.style.width = `${data.percent}%`;
            if (percentTxt) percentTxt.innerText = `${data.percent}%`;
            if (timeTxt) timeTxt.innerText = "MTProto Transfer";
            if (metaTxt) metaTxt.innerText = `${(data.current / (1024 * 1024)).toFixed(1)}MB / ${(data.total / (1024 * 1024)).toFixed(1)}MB`;
            
            // Speed calculation for Telegram phase
            const now = Date.now();
            const timeDiff = (now - lastTgTime) / 1000;
            if (timeDiff >= 0.8) {
                const loadedDiff = data.current - lastTgLoaded;
                const bps = loadedDiff / timeDiff;
                const speed = bps > 1024 * 1024 
                    ? (bps / (1024 * 1024)).toFixed(1) + " MB/s" 
                    : (bps / 1024).toFixed(1) + " KB/s";
                
                if (speedTxt && data.current > 0) speedTxt.innerText = speed;
                lastTgLoaded = data.current;
                lastTgTime = now;
            }
        }
    } catch (e) {
        console.error("Progress poll error", e);
    }
}

if (dropzone && fileInput) {
    dropzone.addEventListener("click", (e) => {
        if (e.target.tagName !== 'BUTTON' && e.target.tagName !== 'INPUT') {
            fileInput.click();
        }
    });
    
    fileInput.addEventListener("change", () => {
        if (fileInput.files.length > 0) {
            uploadFile(fileInput.files[0]);
        }
    });

    ["dragenter", "dragover"].forEach((name) => {
        dropzone.addEventListener(name, (e) => {
            e.preventDefault();
            dropzone.style.borderColor = "var(--blue)";
            dropzone.style.background = "var(--blue-glow)";
        });
    });

    ["dragleave", "drop"].forEach((name) => {
        dropzone.addEventListener(name, (e) => {
            e.preventDefault();
            dropzone.style.borderColor = "";
            dropzone.style.background = "";
        });
    });

    dropzone.addEventListener("drop", (e) => {
        if (e.dataTransfer.files.length > 0) {
            uploadFile(e.dataTransfer.files[0]);
        }
    });
}
