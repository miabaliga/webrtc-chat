from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import List, Dict, Set
import json
import asyncio
from datetime import datetime
import uuid

app = FastAPI(title="WebRTC Chat & Video Calls")


# Store active connections and room data
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, Dict[str, WebSocket]] = {}
        self.user_info: Dict[str, Dict[str, str]] = {}
        self.room_messages: Dict[str, List[Dict]] = {}
        self.call_signals: Dict[str, List[Dict]] = {}

    async def connect(self, websocket: WebSocket, room_id: str, user_id: str, username: str):
        await websocket.accept()
        if room_id not in self.active_connections:
            self.active_connections[room_id] = {}
            self.room_messages[room_id] = []

        self.active_connections[room_id][user_id] = websocket
        self.user_info[user_id] = {
            "username": username,
            "room_id": room_id,
            "connected_at": datetime.now().isoformat()
        }

        # Broadcast user joined
        await self.broadcast_to_room(room_id, {
            "type": "user_joined",
            "user_id": user_id,
            "username": username,
            "timestamp": datetime.now().isoformat()
        }, exclude_user=None)

        # Send existing messages to new user
        await websocket.send_json({
            "type": "history",
            "messages": self.room_messages[room_id][-50:]  # Last 50 messages
        })

        # Send current room users
        users = self.get_room_users(room_id)
        await websocket.send_json({
            "type": "users_list",
            "users": users
        })

    def disconnect(self, user_id: str):
        if user_id in self.user_info:
            room_id = self.user_info[user_id]["room_id"]
            username = self.user_info[user_id]["username"]

            if room_id in self.active_connections and user_id in self.active_connections[room_id]:
                del self.active_connections[room_id][user_id]
            del self.user_info[user_id]

            return room_id, username
        return None, None

    async def broadcast_to_room(self, room_id: str, message: dict, exclude_user: str = None):
        if room_id not in self.active_connections:
            return

        # Store message in history
        if message.get("type") in ["chat", "system"]:
            self.room_messages[room_id].append(message)
            # Keep only last 100 messages
            if len(self.room_messages[room_id]) > 100:
                self.room_messages[room_id] = self.room_messages[room_id][-100:]

        # Broadcast to all users in room
        for user_id, connection in self.active_connections[room_id].items():
            if user_id != exclude_user:
                try:
                    await connection.send_json(message)
                except:
                    pass

    def get_room_users(self, room_id: str) -> List[Dict]:
        if room_id not in self.active_connections:
            return []
        return [
            {
                "user_id": user_id,
                "username": self.user_info.get(user_id, {}).get("username", "Unknown")
            }
            for user_id in self.active_connections[room_id].keys()
        ]

    async def send_to_user(self, user_id: str, message: dict):
        if user_id in self.user_info:
            room_id = self.user_info[user_id]["room_id"]
            if room_id in self.active_connections and user_id in self.active_connections[room_id]:
                await self.active_connections[room_id][user_id].send_json(message)

    def get_all_rooms(self) -> List[str]:
        return list(self.active_connections.keys())


manager = ConnectionManager()


@app.get("/", response_class=HTMLResponse)
async def root():
    return """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WebRTC Chat & Video Calls</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        .container {
            background: white;
            border-radius: 16px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            width: 95%;
            max-width: 1400px;
            height: 90vh;
            display: flex;
            overflow: hidden;
        }

        /* Login Screen */
        .login-screen {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 1000;
        }

        .login-box {
            background: white;
            padding: 40px;
            border-radius: 16px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            width: 100%;
            max-width: 400px;
            text-align: center;
        }

        .login-box h1 {
            color: #667eea;
            margin-bottom: 30px;
            font-size: 28px;
        }

        .form-group {
            margin-bottom: 20px;
            text-align: left;
        }

        .form-group label {
            display: block;
            margin-bottom: 8px;
            color: #555;
            font-weight: 500;
        }

        .form-group input {
            width: 100%;
            padding: 12px 16px;
            border: 2px solid #e0e0e0;
            border-radius: 8px;
            font-size: 16px;
            transition: border-color 0.3s;
        }

        .form-group input:focus {
            outline: none;
            border-color: #667eea;
        }

        .btn-primary {
            width: 100%;
            padding: 14px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.2s, box-shadow 0.2s;
        }

        .btn-primary:hover {
            transform: translateY(-2px);
            box-shadow: 0 10px 20px rgba(102, 126, 234, 0.3);
        }

        /* Main Chat Interface */
        .sidebar {
            width: 300px;
            background: #f8f9fa;
            border-right: 1px solid #e0e0e0;
            display: flex;
            flex-direction: column;
        }

        .sidebar-header {
            padding: 20px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }

        .sidebar-header h2 {
            font-size: 20px;
            margin-bottom: 8px;
        }

        .room-info {
            font-size: 13px;
            opacity: 0.9;
        }

        .users-list {
            flex: 1;
            overflow-y: auto;
            padding: 15px;
        }

        .users-list h3 {
            font-size: 12px;
            color: #888;
            text-transform: uppercase;
            letter-spacing: 1px;
            margin-bottom: 10px;
        }

        .user-item {
            display: flex;
            align-items: center;
            padding: 10px;
            background: white;
            border-radius: 8px;
            margin-bottom: 8px;
            transition: background 0.2s;
        }

        .user-item:hover {
            background: #f0f0f0;
        }

        .user-avatar {
            width: 40px;
            height: 40px;
            border-radius: 50%;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            font-weight: 600;
            margin-right: 12px;
        }

        .user-info {
            flex: 1;
        }

        .user-name {
            font-weight: 500;
            color: #333;
        }

        .user-status {
            font-size: 12px;
            color: #888;
        }

        .call-button {
            padding: 6px 12px;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 6px;
            font-size: 12px;
            cursor: pointer;
            transition: background 0.2s;
        }

        .call-button:hover {
            background: #5568d3;
        }

        .main-content {
            flex: 1;
            display: flex;
            flex-direction: column;
        }

        .chat-header {
            padding: 20px;
            border-bottom: 1px solid #e0e0e0;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .chat-header h1 {
            font-size: 24px;
            color: #333;
        }

        .messages {
            flex: 1;
            overflow-y: auto;
            padding: 20px;
            background: #fafafa;
        }

        .message {
            display: flex;
            margin-bottom: 16px;
            animation: slideIn 0.3s ease;
        }

        @keyframes slideIn {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }

        .message.own {
            flex-direction: row-reverse;
        }

        .message-avatar {
            width: 40px;
            height: 40px;
            border-radius: 50%;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            font-weight: 600;
            font-size: 14px;
            flex-shrink: 0;
        }

        .message.own .message-avatar {
            margin-left: 12px;
        }

        .message:not(.own) .message-avatar {
            margin-right: 12px;
        }

        .message-content {
            max-width: 60%;
        }

        .message-header {
            display: flex;
            align-items: center;
            margin-bottom: 4px;
        }

        .message.own .message-header {
            justify-content: flex-end;
        }

        .message-author {
            font-weight: 600;
            color: #555;
            font-size: 13px;
        }

        .message-time {
            font-size: 11px;
            color: #999;
            margin-left: 8px;
        }

        .message-bubble {
            padding: 12px 16px;
            border-radius: 12px;
            word-wrap: break-word;
        }

        .message.own .message-bubble {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }

        .message:not(.own) .message-bubble {
            background: white;
            color: #333;
            box-shadow: 0 1px 2px rgba(0,0,0,0.1);
        }

        .message.system {
            justify-content: center;
        }

        .message.system .message-bubble {
            background: #e0e0e0;
            color: #666;
            font-size: 13px;
            padding: 8px 16px;
        }

        .input-area {
            padding: 20px;
            border-top: 1px solid #e0e0e0;
            display: flex;
            gap: 12px;
        }

        .input-area input {
            flex: 1;
            padding: 14px 18px;
            border: 2px solid #e0e0e0;
            border-radius: 24px;
            font-size: 15px;
            transition: border-color 0.3s;
        }

        .input-area input:focus {
            outline: none;
            border-color: #667eea;
        }

        .send-button {
            padding: 14px 28px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 24px;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.2s;
        }

        .send-button:hover {
            transform: scale(1.05);
        }

        /* Video Call Modal */
        .video-modal {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: #000;
            z-index: 2000;
        }

        .video-modal.active {
            display: flex;
        }

        .video-container {
            flex: 1;
            display: flex;
            flex-direction: column;
            padding: 20px;
        }

        .remote-video-container {
            flex: 1;
            background: #1a1a1a;
            border-radius: 12px;
            overflow: hidden;
            position: relative;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        .remote-video {
            width: 100%;
            height: 100%;
            object-fit: cover;
        }

        .local-video-container {
            position: absolute;
            bottom: 20px;
            right: 20px;
            width: 240px;
            height: 180px;
            background: #2a2a2a;
            border-radius: 12px;
            overflow: hidden;
            box-shadow: 0 4px 20px rgba(0,0,0,0.5);
        }

        .local-video {
            width: 100%;
            height: 100%;
            object-fit: cover;
        }

        .call-controls {
            display: flex;
            justify-content: center;
            gap: 16px;
            padding: 20px;
        }

        .control-button {
            width: 60px;
            height: 60px;
            border-radius: 50%;
            border: none;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 24px;
            transition: transform 0.2s, background 0.2s;
        }

        .control-button:hover {
            transform: scale(1.1);
        }

        .control-button.mute {
            background: #444;
            color: white;
        }

        .control-button.mute.active {
            background: #dc3545;
        }

        .control-button.video {
            background: #444;
            color: white;
        }

        .control-button.video.active {
            background: #dc3545;
        }

        .control-button.hangup {
            background: #dc3545;
            color: white;
        }

        .control-button.screen-share {
            background: #28a745;
            color: white;
        }

        .call-status {
            position: absolute;
            top: 30px;
            left: 50%;
            transform: translateX(-50%);
            background: rgba(0,0,0,0.7);
            color: white;
            padding: 10px 20px;
            border-radius: 20px;
            font-size: 14px;
        }

        .incoming-call-modal {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.7);
            z-index: 1500;
            align-items: center;
            justify-content: center;
        }

        .incoming-call-modal.active {
            display: flex;
        }

        .incoming-call-box {
            background: white;
            padding: 40px;
            border-radius: 16px;
            text-align: center;
            animation: ring 0.5s ease infinite;
        }

        @keyframes ring {
            0%, 100% { transform: scale(1); }
            50% { transform: scale(1.05); }
        }

        .incoming-call-box h2 {
            margin-bottom: 20px;
            color: #333;
        }

        .call-actions {
            display: flex;
            gap: 16px;
            justify-content: center;
            margin-top: 24px;
        }

        .accept-button {
            padding: 14px 32px;
            background: #28a745;
            color: white;
            border: none;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
        }

        .decline-button {
            padding: 14px 32px;
            background: #dc3545;
            color: white;
            border: none;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
        }

        .typing-indicator {
            display: none;
            padding: 8px 16px;
            color: #999;
            font-size: 13px;
        }

        .typing-indicator.active {
            display: block;
        }

        .typing-indicator span {
            animation: blink 1.4s infinite;
            animation-fill-mode: both;
        }

        .typing-indicator span:nth-child(2) { animation-delay: 0.2s; }
        .typing-indicator span:nth-child(3) { animation-delay: 0.4s; }

        @keyframes blink {
            0% { opacity: 0.2; }
            20% { opacity: 1; }
            100% { opacity: 0.2; }
        }

        .hidden { display: none !important; }
    </style>
</head>
<body>
    <!-- Login Screen -->
    <div class="login-screen" id="loginScreen">
        <div class="login-box">
            <h1>📹 WebRTC Chat</h1>
            <div class="form-group">
                <label>Username</label>
                <input type="text" id="username" placeholder="Enter your username" autocomplete="off">
            </div>
            <div class="form-group">
                <label>Room ID</label>
                <input type="text" id="roomId" placeholder="Enter room name" value="general">
            </div>
            <button class="btn-primary" onclick="joinRoom()">Join Room</button>
        </div>
    </div>

    <!-- Main Chat Interface -->
    <div class="container hidden" id="chatContainer">
        <div class="sidebar">
            <div class="sidebar-header">
                <h2 id="currentRoom">Room: general</h2>
                <div class="room-info">
                    <span id="userCount">0</span> users online
                </div>
            </div>
            <div class="users-list">
                <h3>Online Users</h3>
                <div id="usersList"></div>
            </div>
        </div>

        <div class="main-content">
            <div class="chat-header">
                <h1>💬 Chat</h1>
                <div id="typingIndicator" class="typing-indicator">
                    <span>●</span><span>●</span><span>●</span> Someone is typing...
                </div>
            </div>

            <div class="messages" id="messages"></div>

            <div class="input-area">
                <input type="text" id="messageInput" placeholder="Type a message..." onkeypress="handleKeyPress(event)">
                <button class="send-button" onclick="sendMessage()">Send</button>
            </div>
        </div>
    </div>

    <!-- Video Call Modal -->
    <div class="video-modal" id="videoModal">
        <div class="video-container">
            <div class="remote-video-container">
                <video class="remote-video" id="remoteVideo" autoplay playsinline></video>
                <div class="call-status" id="callStatus">Connecting...</div>
                <div class="local-video-container">
                    <video class="local-video" id="localVideo" autoplay playsinline muted></video>
                </div>
            </div>
            <div class="call-controls">
                <button class="control-button mute" id="muteButton" onclick="toggleMute()" title="Mute/Unmute">🎤</button>
                <button class="control-button video" id="videoButton" onclick="toggleVideo()" title="Camera On/Off">📹</button>
                <button class="control-button screen-share" id="screenShareButton" onclick="toggleScreenShare()" title="Share Screen">🖥️</button>
                <button class="control-button hangup" onclick="hangupCall()" title="End Call">📞</button>
            </div>
        </div>
    </div>

    <!-- Incoming Call Modal -->
    <div class="incoming-call-modal" id="incomingCallModal">
        <div class="incoming-call-box">
            <h2 id="callerName">Incoming call...</h2>
            <p id="callerUsername"></p>
            <div class="call-actions">
                <button class="accept-button" onclick="acceptCall()">Accept</button>
                <button class="decline-button" onclick="declineCall()">Decline</button>
            </div>
        </div>
    </div>

    <script>
        // Configuration
        const WS_URL = 'ws://localhost:8000/ws';
        const STUN_SERVERS = {
            iceServers: [
                { urls: 'stun:stun.l.google.com:19302' },
                { urls: 'stun:stun1.l.google.com:19302' }
            ]
        };

        // State
        let ws = null;
        let userId = null;
        let username = '';
        let roomId = '';
        let localStream = null;
        let remoteStream = null;
        let peerConnection = null;
        let currentCall = null;
        let isCallInitiator = false;
        let isMuted = false;
        let isVideoOff = false;
        let typingTimeout = null;

        // Initialize WebSocket
        function connect() {
            ws = new WebSocket(WS_URL);

            ws.onopen = () => {
                console.log('Connected to server');
            };

            ws.onmessage = async (event) => {
                const data = JSON.parse(event.data);
                await handleMessage(data);
            };

            ws.onclose = () => {
                console.log('Disconnected from server');
                setTimeout(() => connect(), 3000);
            };

            ws.onerror = (error) => {
                console.error('WebSocket error:', error);
            };
        }

        // Handle incoming messages
        async function handleMessage(data) {
            switch (data.type) {
                case 'history':
                    data.messages.forEach(msg => appendMessage(msg));
                    break;

                case 'users_list':
                    updateUsersList(data.users);
                    break;

                case 'user_joined':
                    appendSystemMessage(`${data.username} joined the room`);
                    updateUsersList([{ user_id: data.user_id, username: data.username }]);
                    break;

                case 'user_left':
                    appendSystemMessage(`${data.username} left the room`);
                    break;

                case 'chat':
                    appendMessage(data);
                    break;

                case 'typing':
                    showTypingIndicator(data.username);
                    break;

                case 'incoming_call':
                    showIncomingCall(data);
                    break;

                case 'call_answered':
                    await handleCallAnswered(data);
                    break;

                case 'ice_candidate':
                    await handleIceCandidate(data);
                    break;

                case 'call_ended':
                    endCall();
                    appendSystemMessage('Call ended');
                    break;

                case 'call_declined':
                    endCall();
                    appendSystemMessage(`${data.username} declined the call`);
                    break;
            }
        }

        // Join room
        function joinRoom() {
            username = document.getElementById('username').value.trim();
            roomId = document.getElementById('roomId').value.trim() || 'general';
            userId = 'user_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9);

            if (!username) {
                alert('Please enter a username');
                return;
            }

            // Send join message
            ws.send(JSON.stringify({
                type: 'join',
                user_id: userId,
                username: username,
                room_id: roomId
            }));

            // Update UI
            document.getElementById('loginScreen').classList.add('hidden');
            document.getElementById('chatContainer').classList.remove('hidden');
            document.getElementById('currentRoom').textContent = `Room: ${roomId}`;

            // Focus input
            document.getElementById('messageInput').focus();
        }

        // Send message
        function sendMessage() {
            const input = document.getElementById('messageInput');
            const message = input.value.trim();

            if (!message) return;

            ws.send(JSON.stringify({
                type: 'chat',
                user_id: userId,
                username: username,
                message: message,
                timestamp: new Date().toISOString()
            }));

            input.value = '';
        }

        // Handle enter key
        function handleKeyPress(event) {
            if (event.key === 'Enter') {
                sendMessage();
            } else {
                // Send typing indicator
                ws.send(JSON.stringify({
                    type: 'typing',
                    user_id: userId,
                    username: username
                }));
            }
        }

        // Append message to chat
        function appendMessage(data) {
            const messagesDiv = document.getElementById('messages');
            const isOwn = data.user_id === userId;

            const messageHtml = `
                <div class="message ${isOwn ? 'own' : ''}">
                    ${!isOwn ? `<div class="message-avatar">${data.username.charAt(0).toUpperCase()}</div>` : ''}
                    <div class="message-content">
                        <div class="message-header">
                            <span class="message-author">${isOwn ? 'You' : data.username}</span>
                            <span class="message-time">${formatTime(data.timestamp)}</span>
                        </div>
                        <div class="message-bubble">${escapeHtml(data.message)}</div>
                    </div>
                    ${isOwn ? `<div class="message-avatar">You</div>` : ''}
                </div>
            `;

            messagesDiv.insertAdjacentHTML('beforeend', messageHtml);
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
        }

        // Append system message
        function appendSystemMessage(message) {
            const messagesDiv = document.getElementById('messages');
            const messageHtml = `
                <div class="message system">
                    <div class="message-bubble">${escapeHtml(message)}</div>
                </div>
            `;
            messagesDiv.insertAdjacentHTML('beforeend', messageHtml);
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
        }

        // Update users list
        function updateUsersList(users) {
            const usersListDiv = document.getElementById('usersList');
            document.getElementById('userCount').textContent = users.length;

            const usersHtml = users.map(user => `
                <div class="user-item">
                    <div class="user-avatar">${user.username.charAt(0).toUpperCase()}</div>
                    <div class="user-info">
                        <div class="user-name">${escapeHtml(user.username)}</div>
                        <div class="user-status">Online</div>
                    </div>
                    ${user.user_id !== userId ? `
                        <button class="call-button" onclick="startCall('${user.user_id}', '${user.username}')">
                            📞 Call
                        </button>
                    ` : '<div style="width:50px"></div>'}
                </div>
            `).join('');

            usersListDiv.innerHTML = usersHtml;
        }

        // Show typing indicator
        function showTypingIndicator(typingUser) {
            const indicator = document.getElementById('typingIndicator');
            indicator.classList.add('active');

            clearTimeout(typingTimeout);
            typingTimeout = setTimeout(() => {
                indicator.classList.remove('active');
            }, 2000);
        }

        // Start a call
        async function startCall(targetUserId, targetUsername) {
            try {
                // Get user media
                localStream = await navigator.mediaDevices.getUserMedia({
                    video: true,
                    audio: true
                });

                // Show local video
                document.getElementById('localVideo').srcObject = localStream;

                // Create peer connection
                peerConnection = new RTCPeerConnection(STUN_SERVERS);

                // Add local stream to connection
                localStream.getTracks().forEach(track => {
                    peerConnection.addTrack(track, localStream);
                });

                // Handle remote stream
                peerConnection.ontrack = (event) => {
                    document.getElementById('remoteVideo').srcObject = event.streams[0];
                };

                // Handle ICE candidates
                peerConnection.onicecandidate = (event) => {
                    if (event.candidate) {
                        ws.send(JSON.stringify({
                            type: 'ice_candidate',
                            caller_id: userId,
                            callee_id: targetUserId,
                            candidate: event.candidate
                        }));
                    }
                };

                // Create offer
                const offer = await peerConnection.createOffer();
                await peerConnection.setLocalDescription(offer);

                // Send call request
                ws.send(JSON.stringify({
                    type: 'start_call',
                    caller_id: userId,
                    caller_username: username,
                    callee_id: targetUserId,
                    offer: offer
                }));

                // Show video modal
                document.getElementById('videoModal').classList.add('active');
                document.getElementById('callStatus').textContent = 'Calling...';
                currentCall = { targetUserId, targetUsername };
                isCallInitiator = true;

            } catch (error) {
                console.error('Error starting call:', error);
                alert('Could not access camera/microphone. Please check permissions.');
            }
        }

        // Show incoming call
        function showIncomingCall(data) {
            currentCall = {
                targetUserId: data.caller_id,
                targetUsername: data.caller_username
            };

            document.getElementById('callerName').textContent = `${data.caller_username} is calling...`;
            document.getElementById('callerUsername').textContent = 'Incoming video call';
            document.getElementById('incomingCallModal').classList.add('active');
        }

        // Accept call
        async function acceptCall() {
            try {
                document.getElementById('incomingCallModal').classList.remove('active');

                // Get user media
                localStream = await navigator.mediaDevices.getUserMedia({
                    video: true,
                    audio: true
                });

                document.getElementById('localVideo').srcObject = localStream;

                // Create peer connection
                peerConnection = new RTCPeerConnection(STUN_SERVERS);

                // Add local stream
                localStream.getTracks().forEach(track => {
                    peerConnection.addTrack(track, localStream);
                });

                // Handle remote stream
                peerConnection.ontrack = (event) => {
                    document.getElementById('remoteVideo').srcObject = event.streams[0];
                };

                // Handle ICE candidates
                peerConnection.onicecandidate = (event) => {
                    if (event.candidate) {
                        ws.send(JSON.stringify({
                            type: 'ice_candidate',
                            caller_id: currentCall.targetUserId,
                            callee_id: userId,
                            candidate: event.candidate
                        }));
                    }
                };

                // Set remote description (offer)
                await peerConnection.setRemoteDescription(new RTCSessionDescription(currentCall.offer));

                // Create answer
                const answer = await peerConnection.createAnswer();
                await peerConnection.setLocalDescription(answer);

                // Send answer
                ws.send(JSON.stringify({
                    type: 'answer_call',
                    caller_id: currentCall.targetUserId,
                    callee_id: userId,
                    answer: answer
                }));

                // Show video modal
                document.getElementById('videoModal').classList.add('active');
                document.getElementById('callStatus').textContent = 'Connected';
                isCallInitiator = false;

            } catch (error) {
                console.error('Error accepting call:', error);
                alert('Could not access camera/microphone');
            }
        }

        // Decline call
        function declineCall() {
            document.getElementById('incomingCallModal').classList.remove('active');
            ws.send(JSON.stringify({
                type: 'decline_call',
                caller_id: currentCall.targetUserId,
                username: username
            }));
            currentCall = null;
        }

        // Handle call answered
        async function handleCallAnswered(data) {
            await peerConnection.setRemoteDescription(new RTCSessionDescription(data.answer));
            document.getElementById('callStatus').textContent = 'Connected';
        }

        // Handle ICE candidate
        async function handleIceCandidate(data) {
            if (peerConnection) {
                await peerConnection.addIceCandidate(new RTCIceCandidate(data.candidate));
            }
        }

        // Toggle mute
        function toggleMute() {
            isMuted = !isMuted;
            localStream.getAudioTracks()[0].enabled = !isMuted;
            document.getElementById('muteButton').classList.toggle('active', isMuted);
            document.getElementById('muteButton').textContent = isMuted ? '🔇' : '🎤';
        }

        // Toggle video
        function toggleVideo() {
            isVideoOff = !isVideoOff;
            localStream.getVideoTracks()[0].enabled = !isVideoOff;
            document.getElementById('videoButton').classList.toggle('active', isVideoOff);
            document.getElementById('videoButton').textContent = isVideoOff ? '📷' : '📹';
        }

        // Toggle screen share
        async function toggleScreenShare() {
            try {
                const screenStream = await navigator.mediaDevices.getDisplayMedia({ video: true });
                const screenTrack = screenStream.getVideoTracks()[0];

                // Replace video track with screen share
                const sender = peerConnection.getSenders().find(s => s.track.kind === 'video');
                if (sender) {
                    sender.replaceTrack(screenTrack);
                }

                document.getElementById('localVideo').srcObject = screenStream;
                document.getElementById('screenShareButton').classList.add('active');

                screenTrack.onended = () => {
                    // Revert to camera
                    const cameraTrack = localStream.getVideoTracks()[0];
                    if (sender) {
                        sender.replaceTrack(cameraTrack);
                    }
                    document.getElementById('localVideo').srcObject = localStream;
                    document.getElementById('screenShareButton').classList.remove('active');
                };
            } catch (error) {
                console.error('Error sharing screen:', error);
            }
        }

        // End call
        function hangupCall() {
            if (currentCall) {
                ws.send(JSON.stringify({
                    type: 'end_call',
                    target_user_id: currentCall.targetUserId
                }));
            }
            endCall();
        }

        function endCall() {
            if (localStream) {
                localStream.getTracks().forEach(track => track.stop());
            }
            if (peerConnection) {
                peerConnection.close();
            }

            localStream = null;
            peerConnection = null;
            currentCall = null;

            document.getElementById('videoModal').classList.remove('active');
            document.getElementById('incomingCallModal').classList.remove('active');
        }

        // Utility functions
        function formatTime(isoString) {
            const date = new Date(isoString);
            return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        }

        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        // Initialize on load
        window.onload = () => {
            connect();
        };
    </script>
</body>
</html>
    """


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    # Wait for join message
    await websocket.accept()
    data = await websocket.receive_json()

    if data.get("type") != "join":
        await websocket.close()

    user_id = data.get("user_id")
    username = data.get("username")
    room_id = data.get("room_id")

    if not all([user_id, username, room_id]):
        await websocket.close()

    # Connect user to room
    await manager.connect(websocket, room_id, user_id, username)

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "chat":
                await manager.broadcast_to_room(room_id, {
                    "type": "chat",
                    "user_id": user_id,
                    "username": username,
                    "message": data.get("message"),
                    "timestamp": datetime.now().isoformat()
                }, exclude_user=user_id)

            elif msg_type == "typing":
                await manager.broadcast_to_room(room_id, {
                    "type": "typing",
                    "username": username
                }, exclude_user=user_id)

            elif msg_type == "start_call":
                # Forward call request to target user
                await manager.send_to_user(data.get("callee_id"), {
                    "type": "incoming_call",
                    "caller_id": user_id,
                    "caller_username": username,
                    "offer": data.get("offer")
                })

            elif msg_type == "answer_call":
                # Forward answer to caller
                await manager.send_to_user(data.get("caller_id"), {
                    "type": "call_answered",
                    "answer": data.get("answer")
                })

            elif msg_type == "ice_candidate":
                # Forward ICE candidate
                target_id = data.get("caller_id") if user_id != data.get("caller_id") else data.get("callee_id")
                await manager.send_to_user(target_id, {
                    "type": "ice_candidate",
                    "candidate": data.get("candidate")
                })

            elif msg_type == "end_call":
                await manager.send_to_user(data.get("target_user_id"), {
                    "type": "call_ended"
                })

            elif msg_type == "decline_call":
                await manager.send_to_user(data.get("caller_id"), {
                    "type": "call_declined",
                    "username": username
                })

    except WebSocketDisconnect:
        room_left, username_left = manager.disconnect(user_id)
        if room_left:
            await manager.broadcast_to_room(room_left, {
                "type": "user_left",
                "username": username_left,
                "timestamp": datetime.now().isoformat()
            })


@app.get("/api/rooms")
async def get_rooms():
    """Get list of active rooms"""
    return {"rooms": manager.get_all_rooms()}


@app.get("/api/stats")
async def get_stats():
    """Get platform statistics"""
    total_users = len(manager.user_info)
    total_rooms = len(manager.active_connections)
    return {
        "total_users": total_users,
        "total_rooms": total_rooms,
        "rooms": manager.get_all_rooms()
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
