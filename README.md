### 🎨 Collaborative Python Whiteboard

Hey there\! Welcome to the repository for a real-time, multi-user whiteboard application built with Python. This project allows you and your friends or colleagues to draw, chat, and create together on a shared canvas over a network.

-----

### ✨ What's Inside?

This repo contains two main files:

  * `WhiteboardServer.py`: The brain of the operation. This script runs on one computer, manages all the connected users, and keeps everyone's whiteboard in sync.
  * `WhiteboardClient.py`: The user's interface. This is the application you run to connect to the server, draw on the canvas, and interact with other users.

-----

### 🚀 Features at a Glance

  * **Real-time Drawing**: See what others are drawing as they draw it.
  * **Essential Tools**: Draw with a pen, erase mistakes, or create perfect shapes like circles and rectangles.
  * **Object Control**: Select and move your creations around the canvas.
  * **Text & Images**: Add notes or import images to your shared masterpiece.
  * **Built-in Chat**: A simple chat feature to communicate with everyone on the board.
  * **Save & Share**: Save your work as an image or start fresh with a blank canvas.

-----

### 📋 Getting Started

First things first, you'll need Python 3 and the `Pillow` library to handle images. If you don't have it, you can install it easily:

```bash
pip install Pillow
```

Now, let's get the whiteboard running\!

#### Step 1: Start the Server

One person needs to run the server. Find the IP address of the computer you want to use as the server. From your terminal, run the following command:

```bash
python WhiteboardServer.py
```

The server will display a message confirming it's up and running.

#### Step 2: Connect with the Client

Now, everyone who wants to join needs to run the client. **This is the most important step**: You must open `WhiteboardClient.py` and change the `HOST` variable to match the IP address of the server you just started.

```python
# --- Network Configuration ---
# !!! IMPORTANT: Change this to your server's actual IP address.
HOST = '192.168.100.9' # Replace this with the server's IP address!
PORT = 9999
```

Once that's updated, save the file and run it from your terminal:

```bash
python WhiteboardClient.py
```

The app will prompt you for a name, and then you'll be connected to the collaborative canvas. Happy drawing\!
