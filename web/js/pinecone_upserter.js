import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

app.registerExtension({
    name: "PineconePromptUpserter",
    async nodeCreated(node) {
        if (node.comfyClass === "PineconePromptUpserter") {
            // Listen for backend message to auto-display preview
            const previewHandler = (event) => {
                // Auto-fetch and display preview when backend signals
                fetch('/pinecone_preview_image', { method: 'GET' })
                    .then(response => response.json())
                    .then(data => {
                        if (data.image) {
                            showImagePreview(data.image, node);
                        }
                    })
                    .catch(error => console.error('Error auto-fetching preview:', error));
            };
            
            // Register event listener
            api.addEventListener("pinecone_show_preview", previewHandler);
            
            // Store handler reference for cleanup
            node.pineconePreviewHandler = previewHandler;
            
            // Add image preview widget for manual preview (if user closes popup)
            const imageWidget = node.addWidget("button", "📷 Show Preview", "image_preview", () => {
                // Clicking the preview button fetches and displays the current image
                fetch('/pinecone_preview_image', { method: 'GET' })
                    .then(response => response.json())
                    .then(data => {
                        if (data.image) {
                            // Create or update preview window
                            showImagePreview(data.image, node);
                        }
                    })
                    .catch(error => console.error('Error fetching preview:', error));
            });

            // Auto-fetch preview when node executes
            const originalOnExecuted = node.onExecuted;
            node.onExecuted = function(message) {
                if (originalOnExecuted) {
                    originalOnExecuted.apply(this, arguments);
                }
                // Auto-show preview when waiting for approval
                setTimeout(() => {
                    fetch('/pinecone_preview_image', { method: 'GET' })
                        .then(response => response.json())
                        .then(data => {
                            if (data.image) {
                                showImagePreview(data.image, node);
                            }
                        })
                        .catch(error => console.error('Error:', error));
                }, 100);
            };
        }
    }
});

function showImagePreview(imageDataUrl, node) {
    // Remove existing preview if any
    if (node.previewWindow) {
        node.previewWindow.remove();
    }

    // Create preview container
    const preview = document.createElement('div');
    preview.style.cssText = `
        position: fixed;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        background: #1a1a1a;
        border: 2px solid #4a4a4a;
        border-radius: 8px;
        padding: 16px;
        z-index: 10000;
        box-shadow: 0 4px 20px rgba(0,0,0,0.5);
        max-width: 90vw;
        max-height: 90vh;
    `;

    // Create image element
    const img = document.createElement('img');
    img.src = imageDataUrl;
    img.style.cssText = `
        max-width: 100%;
        max-height: calc(90vh - 150px);
        display: block;
        border-radius: 4px;
    `;

    // Create title
    const title = document.createElement('div');
    title.textContent = 'Prompt Approval Required';
    title.style.cssText = `
        color: white;
        font-size: 18px;
        font-weight: bold;
        margin-bottom: 12px;
        text-align: center;
    `;

    // Create close button
    const closeBtn = document.createElement('button');
    closeBtn.textContent = '×';
    closeBtn.style.cssText = `
        position: absolute;
        top: 8px;
        right: 8px;
        background: #ff4444;
        color: white;
        border: none;
        border-radius: 4px;
        width: 30px;
        height: 30px;
        cursor: pointer;
        font-size: 20px;
        line-height: 1;
    `;
    closeBtn.onclick = () => {
        preview.remove();
        node.previewWindow = null;
    };

    // Create button container
    const buttonContainer = document.createElement('div');
    buttonContainer.style.cssText = `
        display: flex;
        gap: 12px;
        justify-content: center;
        margin-top: 16px;
    `;

    // Create Insert to Index button
    const insertBtn = document.createElement('button');
    insertBtn.textContent = 'Insert to Index';
    insertBtn.style.cssText = `
        background: linear-gradient(to bottom, #4CAF50, #45a049);
        color: white;
        border: none;
        border-radius: 6px;
        padding: 12px 24px;
        font-size: 16px;
        font-weight: bold;
        cursor: pointer;
        box-shadow: 0 2px 4px rgba(0,0,0,0.3);
        transition: all 0.2s;
    `;
    insertBtn.onmouseover = () => {
        insertBtn.style.transform = 'translateY(-2px)';
        insertBtn.style.boxShadow = '0 4px 8px rgba(0,0,0,0.4)';
    };
    insertBtn.onmouseout = () => {
        insertBtn.style.transform = 'translateY(0)';
        insertBtn.style.boxShadow = '0 2px 4px rgba(0,0,0,0.3)';
    };
    insertBtn.onclick = () => {
        fetch('/pinecone_insert', { method: 'GET' })
            .then(response => response.text())
            .then(data => {
                console.log('Insert response:', data);
                preview.remove();
                node.previewWindow = null;
            })
            .catch(error => console.error('Error:', error));
    };

    // Create Cancel button
    const cancelBtn = document.createElement('button');
    cancelBtn.textContent = 'Cancel';
    cancelBtn.style.cssText = `
        background: linear-gradient(to bottom, #f44336, #da190b);
        color: white;
        border: none;
        border-radius: 6px;
        padding: 12px 24px;
        font-size: 16px;
        font-weight: bold;
        cursor: pointer;
        box-shadow: 0 2px 4px rgba(0,0,0,0.3);
        transition: all 0.2s;
    `;
    cancelBtn.onmouseover = () => {
        cancelBtn.style.transform = 'translateY(-2px)';
        cancelBtn.style.boxShadow = '0 4px 8px rgba(0,0,0,0.4)';
    };
    cancelBtn.onmouseout = () => {
        cancelBtn.style.transform = 'translateY(0)';
        cancelBtn.style.boxShadow = '0 2px 4px rgba(0,0,0,0.3)';
    };
    cancelBtn.onclick = () => {
        fetch('/pinecone_cancel', { method: 'GET' })
            .then(response => response.text())
            .then(data => {
                console.log('Cancel response:', data);
                preview.remove();
                node.previewWindow = null;
            })
            .catch(error => console.error('Error:', error));
    };

    // Assemble button container
    buttonContainer.appendChild(insertBtn);
    buttonContainer.appendChild(cancelBtn);

    // Assemble preview
    preview.appendChild(closeBtn);
    preview.appendChild(title);
    preview.appendChild(img);
    preview.appendChild(buttonContainer);
    document.body.appendChild(preview);
    
    // Store reference
    node.previewWindow = preview;
}
