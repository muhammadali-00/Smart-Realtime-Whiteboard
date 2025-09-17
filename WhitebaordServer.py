import socket
import threading
import pickle
import struct
import uuid # Although not directly used for IDs in server, good to have consistent imports

HOST = '192.168.100.9'  # Listen on all available interfaces
PORT = 9999

clients = []
client_names = {} # New: Maps client_socket to client_name
whiteboard_data = {} # Stores canonical item_id (UUID string): data_tuple

HEADER_SIZE = 4

def send_to_client(client_socket, data):
    """Sends data to a specific client, prefixed with its length."""
    try:
        serialized_data = pickle.dumps(data)
        header = struct.pack("!I", len(serialized_data))
        client_socket.sendall(header + serialized_data)
    except Exception as e:
        client_name = client_names.get(client_socket, 'unknown')
        print(f"Error sending data to client {client_name} ({client_socket.getpeername() if client_socket else 'unknown'}): {e}")
        # Clean up client connection if sending fails
        if client_socket in clients:
            clients.remove(client_socket)
            if client_socket in client_names:
                del client_names[client_socket]
            try:
                client_socket.close()
            except:
                pass

def broadcast(data, exclude_conn=None):
    """Sends data to all connected clients, optionally excluding one."""
    for client_socket in list(clients): # Iterate over a copy to allow modification of 'clients'
        if client_socket != exclude_conn:
            send_to_client(client_socket, data)

def recv_all(sock, n):
    """Helper function to receive exactly n bytes from a socket."""
    data = b''
    while len(data) < n:
        try:
            packet = sock.recv(n - len(data))
            if not packet:
                return None # Connection closed or error
            data += packet
        except ConnectionResetError:
            return None
        except Exception as e:
            print(f"Error during recv_all: {e}")
            return None
    return data

def handle_client(conn):
    """Handles communication with a single client."""
    peername = conn.getpeername()
    client_name = "Anonymous" # Default name

    try:
        # First message from client should be their name
        raw_header = recv_all(conn, HEADER_SIZE)
        if not raw_header:
            print(f"Client {peername} disconnected before sending name.")
            return
        msg_len = struct.unpack("!I", raw_header)[0]
        full_msg = recv_all(conn, msg_len)
        if not full_msg:
            print(f"Client {peername} disconnected before sending name.")
            return
        
        initial_msg = pickle.loads(full_msg)
        if initial_msg.get('type') == 'name' and 'data' in initial_msg:
            client_name = initial_msg['data']
            client_names[conn] = client_name
            print(f"[NEW CONNECTION] {client_name} from {peername}")
            broadcast({'type': 'chat', 'data': f"📢 {client_name} has joined the board."}, exclude_conn=conn)
        else:
            print(f"Client {peername} sent unexpected initial message. Assuming anonymous.")
            client_names[conn] = client_name # Store default name

        # Send current whiteboard state to the newly connected client
        if whiteboard_data:
            print(f"Sending sync data to new client {client_name} ({len(whiteboard_data)} items).")
            # Send items in a consistent order (e.g., by ID) for reliable reconstruction
            for item_id in sorted(whiteboard_data.keys()):
                item_data = whiteboard_data[item_id]
                send_to_client(conn, {'type': 'draw', 'data': item_data})

    except Exception as e:
        print(f"Error during initial client handshake with {peername}: {e}")
        if conn in clients:
            clients.remove(conn)
        try:
            conn.close()
        except:
            pass
        return


    while True:
        try:
            raw_header = recv_all(conn, HEADER_SIZE)
            if not raw_header:
                print(f"Client {client_name} ({peername}) disconnected (header read failed).")
                break

            msg_len = struct.unpack("!I", raw_header)[0]

            full_msg = recv_all(conn, msg_len)
            if not full_msg:
                print(f"Client {client_name} ({peername}) disconnected (message read failed).")
                break

            msg = pickle.loads(full_msg)
            msg_type = msg['type']
            msg_data = msg['data']

            if msg_type == 'draw':
                item_id = msg_data[-1]
                whiteboard_data[item_id] = msg_data # Store the full drawing data
                print(f"Draw received from {client_name}: {msg_data[0]} with ID {item_id}")

            elif msg_type == 'reset':
                whiteboard_data.clear()
                print(f"Whiteboard reset received from {client_name}.")

            elif msg_type == 'move':
                item_id_to_move, dx, dy = msg_data
                if item_id_to_move in whiteboard_data:
                    item_info = list(whiteboard_data[item_id_to_move])
                    
                    # Update coordinates based on item type
                    # The coordinates for all draw types are at indices 1 and 2 (x, y)
                    # For shapes like oval, rect, rectangle, x1, y1 are at 3, 4
                    # For text/image, there are only x, y.
                    
                    # Generic update for (x,y)
                    item_info[1] += dx # x
                    item_info[2] += dy # y

                    # For shapes that define x1, y1 (like oval, rect, rectangle)
                    if item_info[0] in ['oval', 'rect', 'rectangle', 'circle', 'square']: # Added new shapes
                        item_info[3] += dx # x1
                        item_info[4] += dy # y1
                    # Triangle is special: (x1, y1, x2, y2, x3, y3, color, item_id)
                    elif item_info[0] == 'triangle':
                        item_info[3] += dx
                        item_info[4] += dy
                        item_info[5] += dx
                        item_info[6] += dy

                    whiteboard_data[item_id_to_move] = tuple(item_info)
                    print(f"Move received from {client_name} for ID {item_id_to_move}")
                else:
                    print(f"Warning: Move command from {client_name} for unknown item ID: {item_id_to_move}")

            elif msg_type == 'resize': # New message type for resizing
                item_id_to_resize, new_coords = msg_data # new_coords will be a tuple (x0, y0, x1, y1)
                if item_id_to_resize in whiteboard_data:
                    item_info = list(whiteboard_data[item_id_to_resize])
                    item_type = item_info[0]

                    if item_type in ['oval', 'rect', 'rectangle', 'circle', 'square']:
                        # For these shapes, new_coords directly map to (x0, y0, x1, y1)
                        item_info[1:5] = new_coords
                    elif item_type == 'text' or item_type == 'image':
                        # For text/image, new_coords are (x, y, x1, y1) representing new bbox
                        # Server updates top-left (x,y) based on resize. Client will handle resizing content.
                        item_info[1] = new_coords[0] # x0
                        item_info[2] = new_coords[1] # y0
                        # No need to store full bbox for text/image on server, client handles resize visually
                        # Server only ensures the correct x,y is stored.
                    elif item_type == 'triangle':
                        # Triangle has 6 coords (x1, y1, x2, y2, x3, y3).
                        # new_coords will be (x0, y0, x1, y1) of its new bounding box.
                        # Server recalculates vertices based on this new bounding box.
                        x0, y0, x1_bb, y1_bb = new_coords
                        mid_x = (x0 + x1_bb) / 2
                        item_info[1], item_info[2] = mid_x, y0      # Apex x, y
                        item_info[3], item_info[4] = x1_bb, y1_bb   # Bottom-right x, y
                        item_info[5], item_info[6] = x0, y1_bb      # Bottom-left x, y
                    
                    whiteboard_data[item_id_to_resize] = tuple(item_info)
                    print(f"Resize received from {client_name} for ID {item_id_to_resize} to {new_coords}")
                else:
                    print(f"Warning: Resize command from {client_name} for unknown item ID: {item_id_to_resize}")

            elif msg_type == 'chat':
                message = msg_data
                print(f"Chat message from {client_name}: {message}")
                # Prepend sender's name to chat message for broadcasting
                broadcast({'type': 'chat', 'data': f"{client_name}: {message}"}, exclude_conn=conn)
                continue # Don't broadcast original message again, broadcast new one

            # Broadcast the message to all other connected clients if not already handled (like chat)
            broadcast(msg, exclude_conn=conn)

        except (EOFError, ConnectionResetError) as e:
            print(f"Client {client_name} ({peername}) disconnected gracefully: {e}")
            break
        except pickle.UnpicklingError as e:
            print(f"Error unpickling data from client {peername}: {e}. Closing connection.")
            break
        except Exception as e:
            print(f"Unhandled error handling client {peername}: {e}. Closing connection.")
            break

    # Clean up client connection
    print(f"Client {client_name} ({peername}) connection closed.")
    if conn in clients:
        clients.remove(conn)
    if conn in client_names:
        del client_names[conn]
    try:
        conn.close()
    except:
        pass

def start_server():
    """Starts the main whiteboard server."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        server.bind((HOST, PORT))
        server.listen()
        print(f"[SERVER STARTED] Listening on {HOST}:{PORT}")
    except Exception as e:
        print(f"Failed to start server: {e}")
        return

    while True:
        try:
            conn, addr = server.accept()
            clients.append(conn)
            thread = threading.Thread(target=handle_client, args=(conn,))
            thread.daemon = True # Allow main program to exit even if threads are running
            thread.start()
        except KeyboardInterrupt:
            print("[SERVER SHUTDOWN] Shutting down server.")
            break
        except Exception as e:
            print(f"Error accepting new connection: {e}")

    server.close()

if __name__ == "__main__":
    start_server()