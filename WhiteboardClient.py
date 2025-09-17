import tkinter as tk
from tkinter import colorchooser, filedialog, simpledialog, messagebox
import socket
import threading
import pickle
from PIL import ImageGrab, Image, ImageTk, ImageDraw
import io
import struct
import uuid

# --- Network Configuration ---
# !!! IMPORTANT: Change this to your server's actual IP address.
# If running server on the same machine, '127.0.0.1' is fine.
# If on another machine, use that machine's actual IP (e.g., '192.168.1.100').
HOST = '192.168.100.9' # Replace with your server's IP address!
PORT = 9999
HEADER_SIZE = 4

# --- Constants for UI ---
BRUSH_SIZES = [1, 3, 5, 8, 12, 18, 25] # Defined brush sizes
HIGHLIGHT_COLOR = 'blue'
HIGHLIGHT_WIDTH = 2
HANDLE_SIZE = 6 # Size of resize handles

class WhiteboardClient:
    def __init__(self, master):
        self.master = master
        self.master.title("Live Whiteboard Client")
        self.master.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.master.geometry("1400x850") # Slightly larger initial window size for new layout

        # Configure grid for the main window:
        # Row 0: Top Toolbar (Tools & Actions)
        # Row 1: Canvas (main drawing area)
        # Row 2: Chat (bottom section)
        self.master.grid_rowconfigure(0, weight=0) # Toolbar row, fixed height
        self.master.grid_rowconfigure(1, weight=1) # Canvas row, expands vertically
        self.master.grid_rowconfigure(2, weight=0) # Chat row, fixed height
        self.master.grid_columnconfigure(0, weight=1) # Single column, expands horizontally

        self.client_name = self.get_client_name()
        if not self.client_name:
            master.destroy()
            return

        # Network setup
        self.client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.client.connect((HOST, PORT))
            # Send client name immediately after connecting
            self.send({'type': 'name', 'data': self.client_name})
        except ConnectionRefusedError:
            messagebox.showerror("Connection Error", "Could not connect to the server. Please ensure the server is running and the IP address is correct.")
            master.destroy()
            return
        except Exception as e:
            messagebox.showerror("Connection Error", f"An error occurred while connecting: {e}")
            master.destroy()
            return

        # UI State
        self.color = 'black'
        self.brush_size_index = 2 # Default to index 2 (size 5)
        self.tool = 'pen' # Default tool
        self.start_x = None
        self.start_y = None
        self.current_shape_id = None # For temporary shapes during drag (e.g., rectangle outline)
        self.selected_object_id = None # Canonical ID of the currently selected object
        self.resize_handle_ids = [] # Tkinter IDs for resize handles
        self.is_resizing = False
        self.resize_direction = None # 'nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'

        # Stores all objects on the canvas, mapping server_item_id (UUID string)
        # to a dictionary containing object details and its local Tkinter canvas ID.
        self.objects = {}
        # Holds PhotoImage references to prevent them from being garbage collected by Tkinter.
        self.image_references = {}

        # --- UI Layout ---

        # 1. Top Toolbar (Tools & Actions)
        self.toolbar_frame = tk.Frame(self.master, bd=2, relief="raised", padx=10, pady=5)
        self.toolbar_frame.grid(row=0, column=0, sticky='ew', padx=10, pady=5)
        # Configure toolbar frame to expand horizontally
        self.toolbar_frame.grid_columnconfigure(0, weight=1) # Make tool buttons fill space
        self.toolbar_frame.grid_columnconfigure(1, weight=1) # Brush size
        self.toolbar_frame.grid_columnconfigure(2, weight=1) # Actions

        # Tool Selection Frame (left side of toolbar)
        tool_frame = tk.LabelFrame(self.toolbar_frame, text="Drawing Tools", padx=5, pady=2)
        tool_frame.grid(row=0, column=0, padx=5, pady=2, sticky='w')

        self.tool_buttons = {}
        # Changed pack to grid within tool_frame for horizontal layout
        self.tool_buttons['color'] = tk.Button(tool_frame, text="Color", command=self.choose_color, **self.get_button_style())
        self.tool_buttons['color'].grid(row=0, column=0, padx=2, pady=2)
        self.tool_buttons['pen'] = tk.Button(tool_frame, text="Pen", command=lambda: self.set_tool('pen'), **self.get_button_style())
        self.tool_buttons['pen'].grid(row=0, column=1, padx=2, pady=2)
        self.tool_buttons['brush'] = tk.Button(tool_frame, text="Brush", command=lambda: self.set_tool('brush'), **self.get_button_style())
        self.tool_buttons['brush'].grid(row=0, column=2, padx=2, pady=2)
        self.tool_buttons['eraser'] = tk.Button(tool_frame, text="Eraser", command=lambda: self.set_tool('eraser'), **self.get_button_style())
        self.tool_buttons['eraser'].grid(row=0, column=3, padx=2, pady=2)
        self.tool_buttons['rectangle'] = tk.Button(tool_frame, text="Rectangle", command=lambda: self.set_tool('rectangle'), **self.get_button_style())
        self.tool_buttons['rectangle'].grid(row=0, column=4, padx=2, pady=2)
        self.tool_buttons['circle'] = tk.Button(tool_frame, text="Circle", command=lambda: self.set_tool('circle'), **self.get_button_style())
        self.tool_buttons['circle'].grid(row=0, column=5, padx=2, pady=2)
        self.tool_buttons['square'] = tk.Button(tool_frame, text="Square", command=lambda: self.set_tool('square'), **self.get_button_style())
        self.tool_buttons['square'].grid(row=0, column=6, padx=2, pady=2)
        self.tool_buttons['triangle'] = tk.Button(tool_frame, text="Triangle", command=lambda: self.set_tool('triangle'), **self.get_button_style())
        self.tool_buttons['triangle'].grid(row=0, column=7, padx=2, pady=2)
        self.tool_buttons['text'] = tk.Button(tool_frame, text="Text", command=lambda: self.set_tool('text'), **self.get_button_style())
        self.tool_buttons['text'].grid(row=0, column=8, padx=2, pady=2)
        self.tool_buttons['image'] = tk.Button(tool_frame, text="Image", command=lambda: self.set_tool('image'), **self.get_button_style())
        self.tool_buttons['image'].grid(row=0, column=9, padx=2, pady=2)
        self.tool_buttons['select'] = tk.Button(tool_frame, text="Select/Move/Resize", command=lambda: self.set_tool('select'), **self.get_button_style())
        self.tool_buttons['select'].grid(row=0, column=10, padx=5, pady=2)

        # Brush Size (center of toolbar)
        size_frame = tk.LabelFrame(self.toolbar_frame, text="Brush Size", padx=5, pady=2)
        size_frame.grid(row=0, column=1, padx=5, pady=2)
        
        self.brush_size_scale = tk.Scale(size_frame, from_=0, to_=len(BRUSH_SIZES) - 1, 
                                        orient='horizontal', command=self.update_brush_size,
                                        showvalue=False, length=120, sliderrelief="raised")
        self.brush_size_scale.set(self.brush_size_index)
        self.brush_size_scale.pack(side='left', padx=2, pady=2)
        self.brush_size_label = tk.Label(size_frame, text=f"Size: {BRUSH_SIZES[self.brush_size_index]}px")
        self.brush_size_label.pack(side='left', padx=2, pady=2)

        # General Actions (right side of toolbar)
        action_frame = tk.LabelFrame(self.toolbar_frame, text="Board Actions", padx=5, pady=2)
        action_frame.grid(row=0, column=2, padx=5, pady=2, sticky='e')
        tk.Button(action_frame, text="Reset Board", command=self.reset_board, **self.get_button_style(bg='salmon')).pack(side='left', padx=2, pady=2)
        tk.Button(action_frame, text="Save Canvas", command=self.save_canvas, **self.get_button_style()).pack(side='left', padx=2, pady=2)


        # 2. Canvas (main drawing area)
        self.canvas = tk.Canvas(self.master, bg='white', bd=2, relief="sunken")
        self.canvas.grid(row=1, column=0, sticky='nsew', padx=10, pady=10) # Use grid for better layout
        self.canvas.bind('<Button-1>', self.on_button_press)
        self.canvas.bind('<B1-Motion>', self.on_mouse_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_button_release)
        self.canvas.bind('<Motion>', self.on_mouse_motion) # For changing cursor on handles

        # 3. Chat interface (bottom section)
        self.chat_frame = tk.LabelFrame(self.master, text="Chat", padx=10, pady=5)
        self.chat_frame.grid(row=2, column=0, sticky='ew', padx=10, pady=5) # Place at bottom, spans width
        
        self.chat_log = tk.Text(self.chat_frame, height=5, state='disabled', wrap='word', bg='lightgray', fg='black', font=('Arial', 9))
        self.chat_log.pack(padx=5, pady=5, fill='both', expand=True)
        self.chat_entry = tk.Entry(self.chat_frame, bg='white', fg='black', font=('Arial', 10), relief="flat", bd=2)
        self.chat_entry.pack(padx=5, pady=5, fill='x')
        self.chat_entry.bind('<Return>', self.send_chat)

        # Initialize tool selection highlight
        self.update_tool_button_highlight()

        # Start listening for server messages in a separate thread
        self.listen_thread = threading.Thread(target=self.listen_server, daemon=True)
        self.listen_thread.start()
    
    def get_button_style(self, bg='#e0e0e0', fg='black', font=('Arial', 9, 'bold'), relief='raised', bd=2, activebackground='#c0c0c0', activeforeground='black'):
        return {
            'bg': bg,
            'fg': fg,
            'font': font,
            'relief': relief,
            'bd': bd,
            'activebackground': activebackground,
            'activeforeground': activeforeground
        }

    def get_client_name(self):
        """Prompts the user to enter their name."""
        name = ""
        while not name:
            name = simpledialog.askstring("Whiteboard Client", "Enter your name:", parent=self.master)
            if name is None: # User cancelled
                return None
            if not name.strip():
                messagebox.showwarning("Invalid Name", "Name cannot be empty. Please enter a name.")
        return name.strip()

    def update_brush_size(self, val):
        """Updates the brush size based on the scale value."""
        self.brush_size_index = int(val)
        self.brush_size = BRUSH_SIZES[self.brush_size_index]
        self.brush_size_label.config(text=f"Size: {self.brush_size}px")

    def update_tool_button_highlight(self):
        """Updates the visual highlight of the currently selected tool button."""
        for tool_name, button in self.tool_buttons.items():
            if tool_name == self.tool:
                button.config(relief='sunken', bg='#a0e0ff') # Highlight color for selected tool
            else:
                # Reset to default style. Make sure 'color' button keeps its special handling for color pick.
                default_style = self.get_button_style()
                button.config(relief=default_style['relief'], bg=default_style['bg'])
                if tool_name == 'select': # Special case for select tool's default color
                     button.config(bg='lightblue')

    def set_tool(self, tool):
        """Sets the active drawing tool."""
        self.tool = tool
        self.unhighlight_object() # Unhighlight any object when changing tools
        self.selected_object_id = None # Deselect any object when changing tools
        self.remove_resize_handles()
        
        # Unbind previous temporary binds from text/image placement
        self.canvas.unbind('<Button-1>') # Unbind default button press
        self.canvas.unbind('<B1-Motion>')
        self.canvas.unbind('<ButtonRelease-1>')
        self.canvas.bind('<Button-1>', self.on_button_press) # Rebind
        self.canvas.bind('<B1-Motion>', self.on_mouse_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_button_release)

        # Update button highlight
        self.update_tool_button_highlight()

        # Prompt for text/image content immediately
        if tool == 'text':
            self.add_text_prompt()
        elif tool == 'image':
            self.add_image_prompt()
        
        self.canvas.config(cursor="arrow") # Reset cursor

    def choose_color(self):
        """Opens a color chooser dialog and sets the current drawing color."""
        color_code = colorchooser.askcolor(self.color)[1]
        if color_code is not None:
            self.color = color_code
        self.set_tool(self.tool) # Re-select current tool to refresh highlight if needed

    def on_button_press(self, event):
        """Handles mouse button press events on the canvas."""
        self.start_x, self.start_y = event.x, event.y

        if self.tool == 'select':
            # Check if clicked on a resize handle first
            handle_clicked_ids = self.canvas.find_withtag("resize_handle_tag")
            clicked_item_ids = self.canvas.find_withtag(tk.CURRENT)
            
            is_handle_click = False
            for item_id in clicked_item_ids:
                if item_id in handle_clicked_ids:
                    self.is_resizing = True
                    # Get the specific handle tag (e.g., 'nw_handle')
                    for tag in self.canvas.gettags(item_id):
                        if tag.endswith('_handle'):
                            self.resize_direction = tag.replace('_handle', '')
                            break
                    print(f"Started resizing with {self.resize_direction}")
                    is_handle_click = True
                    break
            
            if not is_handle_click:
                self.is_resizing = False
                self.select_object(event.x, event.y)
                # If object selected, but not a handle, we're ready to move
                if self.selected_object_id:
                    self.canvas.config(cursor="fleur") # Move cursor
        
        # Handle temporary shape drawing for rectangle, circle, square, triangle
        elif self.tool in ['rectangle', 'circle', 'square', 'triangle']:
            if self.current_shape_id: # Clear any previous temporary shape if it exists
                self.canvas.delete(self.current_shape_id)
            
            if self.tool == 'rectangle':
                self.current_shape_id = self.canvas.create_rectangle(self.start_x, self.start_y, self.start_x, self.start_y,
                                                                    outline=self.color, dash=(2, 2), width=1)
            elif self.tool == 'circle':
                self.current_shape_id = self.canvas.create_oval(self.start_x, self.start_y, self.start_x, self.start_y,
                                                                outline=self.color, dash=(2, 2), width=1)
            elif self.tool == 'square':
                self.current_shape_id = self.canvas.create_rectangle(self.start_x, self.start_y, self.start_x, self.start_y,
                                                                    outline=self.color, dash=(2, 2), width=1)
            elif self.tool == 'triangle':
                # Triangles are tricky for live drag feedback, just track start
                # The actual triangle will be drawn on release.
                # For now, no temporary shape during drag for triangle.
                pass


    def on_mouse_drag(self, event):
        """Handles mouse drag events on the canvas."""
        x, y = event.x, event.y

        if self.tool == 'pen':
            item_id = self.generate_unique_id()
            # For pen, we draw small ovals
            local_tk_id = self.canvas.create_oval(self.start_x, self.start_y, x, y, fill=self.color, outline=self.color, width=1)
            self.objects[item_id] = {'type': 'oval', 'coords': (self.start_x, self.start_y, x, y), 'color': self.color, 'local_id': local_tk_id}
            self.send({'type': 'draw', 'data': ('oval', self.start_x, self.start_y, x, y, self.color, item_id)})
            self.start_x, self.start_y = x, y # Update start for continuous drawing
        elif self.tool == 'brush':
            item_id = self.generate_unique_id()
            size = BRUSH_SIZES[self.brush_size_index]
            local_tk_id = self.canvas.create_oval(x - size/2, y - size/2, x + size/2, y + size/2, fill=self.color, outline=self.color)
            self.objects[item_id] = {'type': 'oval', 'coords': (x - size/2, y - size/2, x + size/2, y + size/2), 'color': self.color, 'local_id': local_tk_id}
            self.send({'type': 'draw', 'data': ('oval', x - size/2, y - size/2, x + size/2, y + size/2, self.color, item_id)})
        elif self.tool == 'eraser':
            item_id = self.generate_unique_id()
            erase_size = 20 # Fixed eraser size
            local_tk_id = self.canvas.create_rectangle(x - erase_size/2, y - erase_size/2, x + erase_size/2, y + erase_size/2, fill='white', outline='white')
            self.objects[item_id] = {'type': 'rect', 'coords': (x - erase_size/2, y - erase_size/2, x + erase_size/2, y + erase_size/2), 'color': 'white', 'local_id': local_tk_id}
            # Note: Server's 'rect' for eraser might need to store w,h, or just x0,y0,x1,y1
            # For simplicity, sending x0,y0,x1,y1 here as well.
            self.send({'type': 'draw', 'data': ('rect', x - erase_size/2, y - erase_size/2, x + erase_size/2, y + erase_size/2, 'white', item_id)}) 
        
        elif self.tool in ['rectangle', 'circle', 'square'] and self.current_shape_id:
            if self.tool == 'rectangle':
                self.canvas.coords(self.current_shape_id, self.start_x, self.start_y, x, y)
            elif self.tool == 'circle':
                # Draw a circle inscribed in the bounding box
                # Calculate bounding box for the circle based on largest dimension
                diameter = max(abs(x - self.start_x), abs(y - self.start_y))
                center_x = self.start_x + (x - self.start_x) / 2
                center_y = self.start_y + (y - self.start_y) / 2
                x0, y0 = center_x - diameter / 2, center_y - diameter / 2
                x1, y1 = center_x + diameter / 2, center_y + diameter / 2
                self.canvas.coords(self.current_shape_id, x0, y0, x1, y1)
            elif self.tool == 'square':
                # Ensure square sides are equal to the larger of dx or dy
                side = max(abs(x - self.start_x), abs(y - self.start_y))
                # Determine the correct corner based on drag direction
                end_x = self.start_x + (side if x > self.start_x else -side)
                end_y = self.start_y + (side if y > self.start_y else -side)
                self.canvas.coords(self.current_shape_id, self.start_x, self.start_y, end_x, end_y)

        elif self.tool == 'select':
            if self.is_resizing and self.selected_object_id:
                self.perform_resize(self.selected_object_id, x, y, self.resize_direction)
            elif self.selected_object_id and not self.is_resizing:
                dx = x - self.start_x
                dy = y - self.start_y
                self.move_object(self.selected_object_id, dx, dy)
                self.start_x, self.start_y = x, y # Update start_x,y for continuous dragging

    def on_button_release(self, event):
        """Handles mouse button release events on the canvas."""
        x, y = event.x, event.y

        if self.tool in ['rectangle', 'circle', 'square']:
            if self.current_shape_id:
                coords = self.canvas.coords(self.current_shape_id)
                self.canvas.delete(self.current_shape_id) # Remove temporary shape
                
                # Draw permanent shape only if it has a noticeable size
                x0, y0, x1, y1 = coords
                # Normalize coordinates so x0 <= x1 and y0 <= y1
                x0, x1 = min(x0, x1), max(x0, x1)
                y0, y1 = min(y0, y1), max(y0, y1)

                if abs(x1 - x0) > 1 and abs(y1 - y0) > 1:
                    item_id = self.generate_unique_id()
                    if self.tool == 'rectangle':
                        local_tk_id = self.canvas.create_rectangle(x0, y0, x1, y1, outline=self.color, width=1)
                        self.objects[item_id] = {'type': 'rectangle', 'coords': (x0, y0, x1, y1), 'color': self.color, 'local_id': local_tk_id}
                        self.send({'type': 'draw', 'data': ('rectangle', x0, y0, x1, y1, self.color, item_id)})
                    elif self.tool == 'circle':
                        local_tk_id = self.canvas.create_oval(x0, y0, x1, y1, outline=self.color, width=1)
                        self.objects[item_id] = {'type': 'circle', 'coords': (x0, y0, x1, y1), 'color': self.color, 'local_id': local_tk_id}
                        self.send({'type': 'draw', 'data': ('circle', x0, y0, x1, y1, self.color, item_id)})
                    elif self.tool == 'square':
                        # Re-calculate for perfect square on release
                        side = max(abs(x - self.start_x), abs(y - self.start_y))
                        
                        x1_final = self.start_x + (side if x > self.start_x else -side)
                        y1_final = self.start_y + (side if y > self.start_y else -side)
                        
                        # Ensure x0 <= x1 and y0 <= y1 for create_rectangle
                        x0_norm, y0_norm, x1_norm, y1_norm = min(self.start_x, x1_final), min(self.start_y, y1_final), max(self.start_x, x1_final), max(self.start_y, y1_final)

                        local_tk_id = self.canvas.create_rectangle(x0_norm, y0_norm, x1_norm, y1_norm, outline=self.color, width=1)
                        self.objects[item_id] = {'type': 'square', 'coords': (x0_norm, y0_norm, x1_norm, y1_norm), 'color': self.color, 'local_id': local_tk_id}
                        self.send({'type': 'draw', 'data': ('square', x0_norm, y0_norm, x1_norm, y1_norm, self.color, item_id)})
                self.current_shape_id = None # Reset temporary shape ID

        elif self.tool == 'triangle':
            if abs(x - self.start_x) > 1 and abs(y - self.start_y) > 1:
                item_id = self.generate_unique_id()
                # For triangle, we define 3 points
                x1_t, y1_t = self.start_x, self.start_y # Top vertex (anchor)
                x2_t, y2_t = x, y # Bottom right vertex
                x3_t, y3_t = self.start_x - (x - self.start_x), y # Bottom left vertex (symmetrical to x2_t)

                local_tk_id = self.canvas.create_polygon(x1_t, y1_t, x2_t, y2_t, x3_t, y3_t, outline=self.color, fill='', width=1)
                self.objects[item_id] = {'type': 'triangle', 'coords': (x1_t, y1_t, x2_t, y2_t, x3_t, y3_t), 'color': self.color, 'local_id': local_tk_id}
                self.send({'type': 'draw', 'data': ('triangle', x1_t, y1_t, x2_t, y2_t, x3_t, y3_t, self.color, item_id)})
        
        elif self.tool == 'select':
            self.is_resizing = False
            self.resize_direction = None
            if self.selected_object_id:
                # After moving/resizing, redraw handles in new position
                self.remove_resize_handles()
                self.draw_resize_handles(self.selected_object_id)
                self.canvas.config(cursor="arrow") # Reset cursor

        self.start_x = None # Reset starting coordinates
        self.start_y = None

    def on_mouse_motion(self, event):
        """Changes cursor based on hover over resize handles."""
        if self.tool == 'select' and self.selected_object_id:
            x, y = event.x, event.y
            # Check if mouse is over any resize handle
            for handle_id in self.resize_handle_ids:
                hx0, hy0, hx1, hy1 = self.canvas.coords(handle_id)
                if hx0 <= x <= hx1 and hy0 <= y <= hy1:
                    handle_tag = self.canvas.gettags(handle_id)[1] # e.g., 'nw_handle'
                    if 'nw' in handle_tag or 'se' in handle_tag:
                        self.canvas.config(cursor="sizing nwse")
                    elif 'ne' in handle_tag or 'sw' in handle_tag:
                        self.canvas.config(cursor="sizing nesw")
                    elif 'n' in handle_tag or 's' in handle_tag:
                        self.canvas.config(cursor="sizing ns")
                    elif 'e' in handle_tag or 'w' in handle_tag:
                        self.canvas.config(cursor="sizing ew")
                    return # Cursor is set, exit
            
            # If not hovering over a handle, but an object is selected, show move cursor
            if self.selected_object_id:
                # Get the local Tkinter ID of the selected object
                obj_local_id = self.objects[self.selected_object_id].get('local_id')
                if obj_local_id:
                    # Check if mouse is over the selected object itself
                    x0, y0, x1, y1 = self.canvas.bbox(obj_local_id)
                    if x0 <= x <= x1 and y0 <= y <= y1:
                        self.canvas.config(cursor="fleur")
                        return

            self.canvas.config(cursor="arrow") # Default cursor

    def generate_unique_id(self):
        """Generates a globally unique ID using UUID4 for whiteboard items."""
        return str(uuid.uuid4())
    
    def add_text_prompt(self):
        """Prompts the user for text input and prepares for placement on canvas."""
        text_input = simpledialog.askstring("Input", "Enter text:", parent=self.master)
        if text_input:
            # Bind the canvas to handle the click event for text placement
            # Temporarily unbind default click handlers
            self.canvas.unbind('<Button-1>')
            self.canvas.unbind('<B1-Motion>')
            self.canvas.unbind('<ButtonRelease-1>')
            self.canvas.bind('<Button-1>', lambda e: self.place_text_on_canvas(e, text_input))
            messagebox.showinfo("Place Text", "Click on the canvas where you want to place the text.", parent=self.master)
        else:
            self.set_tool('select') # Revert to select if text input is cancelled

    def place_text_on_canvas(self, event, text_input):
        """Places the entered text on the canvas at the clicked coordinates."""
        x, y = event.x, event.y
        item_id = self.generate_unique_id()
        local_tk_id = self.canvas.create_text(x, y, text=text_input, fill=self.color, anchor='nw', font=('Arial', 16)) # Default font
        self.objects[item_id] = {'type': 'text', 'coords': (x, y), 'text': text_input, 'color': self.color, 'local_id': local_tk_id}
        self.send({'type': 'draw', 'data': ('text', x, y, text_input, self.color, item_id)})
        # Rebind default canvas handlers
        self.canvas.unbind('<Button-1>')
        self.canvas.unbind('<B1-Motion>')
        self.canvas.unbind('<ButtonRelease-1>')
        self.canvas.bind('<Button-1>', self.on_button_press)
        self.canvas.bind('<B1-Motion>', self.on_mouse_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_button_release)
        self.set_tool('select') # Revert to select tool after placement

    def add_image_prompt(self):
        """Prompts the user to select an image file and prepares for placement."""
        path = filedialog.askopenfilename(filetypes=[("Image files", "*.png *.jpg *.jpeg *.gif")])
        if path:
            try:
                img_pil = Image.open(path)
                max_size = (300, 300) 
                img_pil.thumbnail(max_size, Image.Resampling.LANCZOS) # Resize for efficiency
                
                img_data = io.BytesIO()
                img_pil.save(img_data, format='PNG') # Standardize to PNG for network
                img_bytes = img_data.getvalue()

                # Temporarily unbind default click handlers
                self.canvas.unbind('<Button-1>')
                self.canvas.unbind('<B1-Motion>')
                self.canvas.unbind('<ButtonRelease-1>')
                self.canvas.bind('<Button-1>', lambda e: self.place_image_on_canvas(e, img_bytes))
                messagebox.showinfo("Place Image", "Click on the canvas where you want to place the image.", parent=self.master)
            except Exception as e:
                messagebox.showerror("Image Error", f"Could not load image: {e}", parent=self.master)
        else:
            self.set_tool('select') # Revert if image selection is cancelled

    def place_image_on_canvas(self, event, img_bytes):
        """Places the selected image on the canvas at the clicked coordinates."""
        x, y = event.x, event.y
        
        img_pil = Image.open(io.BytesIO(img_bytes))
        img_tk = ImageTk.PhotoImage(img_pil) # Convert PIL Image to Tkinter PhotoImage
        
        item_id = self.generate_unique_id()
        local_tk_id = self.canvas.create_image(x, y, anchor='nw', image=img_tk)
        
        self.image_references[item_id] = img_tk # Keep a reference to prevent garbage collection
        self.objects[item_id] = {'type': 'image', 'coords': (x, y), 'img_bytes': img_bytes, 'local_id': local_tk_id}
        self.send({'type': 'draw', 'data': ('image', x, y, img_bytes, item_id)})
        # Rebind default canvas handlers
        self.canvas.unbind('<Button-1>')
        self.canvas.unbind('<B1-Motion>')
        self.canvas.unbind('<ButtonRelease-1>')
        self.canvas.bind('<Button-1>', self.on_button_press)
        self.canvas.bind('<B1-Motion>', self.on_mouse_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_button_release)
        self.set_tool('select')

    def select_object(self, x, y):
        """Selects an object on the canvas at the given coordinates."""
        self.unhighlight_object() # Clear previous highlight
        self.remove_resize_handles()
        
        local_tk_items_at_click = self.canvas.find_overlapping(x - 1, y - 1, x + 1, y + 1)
        
        found_server_id = None
        for local_tk_id_candidate in local_tk_items_at_click:
            # Iterate through all items under the click, excluding highlight and resize handles
            tags = self.canvas.gettags(local_tk_id_candidate)
            if "resize_handle_tag" not in tags and "selection_highlight" not in tags:
                # Check if this Tkinter ID corresponds to one of our stored objects
                for server_id, obj_data in self.objects.items():
                    if obj_data.get('local_id') == local_tk_id_candidate:
                        found_server_id = server_id
                        break
            if found_server_id:
                break # Found a valid object

        if found_server_id:
            self.selected_object_id = found_server_id
            self.highlight_object(found_server_id)
            self.draw_resize_handles(found_server_id)
        else:
            self.selected_object_id = None

    def highlight_object(self, item_id_to_highlight):
        """Highlights the specified object on the canvas."""
        obj_data = self.objects.get(item_id_to_highlight)
        if not obj_data:
            return

        local_tk_id = obj_data.get('local_id')
        
        # Get bounding box for the object
        bbox = self.canvas.bbox(local_tk_id)
        if not bbox: return # Object might not be visible or valid

        # Draw a rectangle around the object for highlighting
        highlight_rect_id = self.canvas.create_rectangle(bbox, outline=HIGHLIGHT_COLOR, width=HIGHLIGHT_WIDTH, tags="selection_highlight")
        self.canvas.tag_lower(highlight_rect_id, local_tk_id) # Draw highlight behind object
        self.objects[item_id_to_highlight]['highlight_rect_id'] = highlight_rect_id

    def unhighlight_object(self):
        """Removes highlight from the currently selected object."""
        # Use tags to delete all highlights efficiently
        self.canvas.delete("selection_highlight")
        for obj_data in self.objects.values():
            if 'highlight_rect_id' in obj_data:
                del obj_data['highlight_rect_id']
        # self.selected_object_id = None # Do not clear selected_object_id here, as it's used after unhighlight

    def draw_resize_handles(self, item_id):
        """Draws resize handles around the selected object."""
        obj_data = self.objects.get(item_id)
        if not obj_data or not obj_data.get('local_id'):
            return

        bbox = self.canvas.bbox(obj_data['local_id'])
        if not bbox: return

        x0, y0, x1, y1 = bbox
        
        handles = [
            (x0, y0, 'nw_handle', 'sizing nwse'), # Northwest
            ((x0 + x1) / 2, y0, 'n_handle', 'sizing ns'),   # North
            (x1, y0, 'ne_handle', 'sizing nesw'), # Northeast
            (x1, (y0 + y1) / 2, 'e_handle', 'sizing ew'),   # East
            (x1, y1, 'se_handle', 'sizing nwse'), # Southeast
            ((x0 + x1) / 2, y1, 's_handle', 'sizing ns'),   # South
            (x0, y1, 'sw_handle', 'sizing nesw'), # Southwest
            (x0, (y0 + y1) / 2, 'w_handle', 'sizing ew')    # West
        ]

        self.resize_handle_ids = []
        for hx, hy, tag, cursor_type in handles:
            handle_id = self.canvas.create_rectangle(hx - HANDLE_SIZE/2, hy - HANDLE_SIZE/2,
                                                    hx + HANDLE_SIZE/2, hy + HANDLE_SIZE/2,
                                                    fill=HIGHLIGHT_COLOR, outline='black', tags=("resize_handle_tag", tag))
            self.resize_handle_ids.append(handle_id)
            self.canvas.tag_raise(handle_id) # Ensure handles are on top
            # Set cursor for handles dynamically via on_mouse_motion

    def remove_resize_handles(self):
        """Removes all resize handles from the canvas."""
        for handle_id in self.resize_handle_ids:
            self.canvas.delete(handle_id)
        self.resize_handle_ids = []
        # self.canvas.config(cursor="arrow") # Reset cursor - handled by on_mouse_motion

    def perform_resize(self, item_id, current_x, current_y, direction):
        """Resizes the selected object based on drag direction."""
        obj_data = self.objects.get(item_id)
        if not obj_data: return

        local_tk_id = obj_data['local_id']
        original_bbox = self.canvas.bbox(local_tk_id)
        if not original_bbox: return
        x0_orig, y0_orig, x1_orig, y1_orig = original_bbox

        new_x0, new_y0, new_x1, new_y1 = x0_orig, y0_orig, x1_orig, y1_orig

        # Calculate new bounding box based on drag direction
        if 'w' in direction: new_x0 = current_x
        if 'e' in direction: new_x1 = current_x
        if 'n' in direction: new_y0 = current_y
        if 's' in direction: new_y1 = current_y

        # Maintain aspect ratio for images/squares/circles
        obj_type = obj_data['type']
        if obj_type in ['image', 'square', 'circle']:
            orig_width = abs(x1_orig - x0_orig)
            orig_height = abs(y1_orig - y0_orig)

            # Avoid division by zero if original dimensions were zero (e.g., initial click for new shape)
            aspect_ratio = orig_width / orig_height if orig_height != 0 else 1.0 

            current_width_calc = abs(new_x1 - new_x0)
            current_height_calc = abs(new_y1 - new_y0)
            
            # Decide which dimension to prioritize for aspect ratio
            # Prioritize the dimension being directly dragged
            
            if 'w' in direction or 'e' in direction: # Width is changing due to drag
                if aspect_ratio != 0: # Avoid division by zero
                    new_height_adjusted = current_width_calc / aspect_ratio
                    # Adjust the y-coordinate that is not being directly dragged
                    if 'n' in direction: # dragged NW or NE
                        new_y0 = y1_orig - new_height_adjusted
                    elif 's' in direction: # dragged SW or SE
                        new_y1 = y0_orig + new_height_adjusted
                    else: # dragged W or E (adjust height relative to original top/bottom)
                        mid_y = (y0_orig + y1_orig) / 2
                        new_y0 = mid_y - (new_height_adjusted / 2)
                        new_y1 = mid_y + (new_height_adjusted / 2)
            elif 'n' in direction or 's' in direction: # Height is changing due to drag
                new_width_adjusted = current_height_calc * aspect_ratio
                # Adjust the x-coordinate that is not being directly dragged
                if 'w' in direction: # dragged NW or SW
                    new_x0 = x1_orig - new_width_adjusted
                elif 'e' in direction: # dragged NE or SE
                    new_x1 = x0_orig + new_width_adjusted
                else: # dragged N or S (adjust width relative to original left/right)
                    mid_x = (x0_orig + x1_orig) / 2
                    new_x0 = mid_x - (new_width_adjusted / 2)
                    new_x1 = mid_x + (new_width_adjusted / 2)
            
            # For square/circle, ensure square aspect ratio (1:1) regardless of drag direction
            if obj_type in ['square', 'circle']:
                side = max(abs(new_x1 - new_x0), abs(new_y1 - new_y0))
                
                # Re-calculate based on the largest dimension, preserving the starting corner
                if 'w' in direction: # Left side drag
                    new_x0 = x1_orig - side
                    if 'n' in direction: new_y0 = y1_orig - side
                    elif 's' in direction: new_y1 = y0_orig + side
                    else: # Only W drag
                        mid_y_orig = (y0_orig + y1_orig) / 2
                        new_y0 = mid_y_orig - side / 2
                        new_y1 = mid_y_orig + side / 2
                elif 'e' in direction: # Right side drag
                    new_x1 = x0_orig + side
                    if 'n' in direction: new_y0 = y1_orig - side
                    elif 's' in direction: new_y1 = y0_orig + side
                    else: # Only E drag
                        mid_y_orig = (y0_orig + y1_orig) / 2
                        new_y0 = mid_y_orig - side / 2
                        new_y1 = mid_y_orig + side / 2
                elif 'n' in direction: # Top side drag (no W/E)
                    new_y0 = y1_orig - side
                    mid_x_orig = (x0_orig + x1_orig) / 2
                    new_x0 = mid_x_orig - side / 2
                    new_x1 = mid_x_orig + side / 2
                elif 's' in direction: # Bottom side drag (no W/E)
                    new_y1 = y0_orig + side
                    mid_x_orig = (x0_orig + x1_orig) / 2
                    new_x0 = mid_x_orig - side / 2
                    new_x1 = mid_x_orig + side / 2
                
        # Normalize coordinates so x0 <= x1 and y0 <= y1
        final_x0, final_x1 = min(new_x0, new_x1), max(new_x0, new_x1)
        final_y0, final_y1 = min(new_y0, new_y1), max(new_y0, new_y1)

        # Prevent objects from disappearing (minimum size)
        min_dim = 5
        if abs(final_x1 - final_x0) < min_dim or abs(final_y1 - final_y0) < min_dim: 
            return # Don't resize if it makes it too small

        # Apply coordinates change locally
        # For shapes, it's (x0,y0,x1,y1)
        # For text/image, it's (x,y) of anchor
        if obj_type in ['oval', 'rect', 'rectangle', 'circle', 'square']:
            self.canvas.coords(local_tk_id, final_x0, final_y0, final_x1, final_y1)
        elif obj_type == 'text':
            self.canvas.coords(local_tk_id, final_x0, final_y0) # Text anchor is 'nw'
            current_font = self.canvas.itemcget(local_tk_id, 'font')
            font_parts = list(self.master.tk.splitlist(current_font))
            new_font_size = max(8, int((final_y1 - final_y0) / 1.5)) # Adjust font size based on height
            if len(font_parts) > 1: font_parts[1] = str(new_font_size)
            else: font_parts.insert(1, str(new_font_size))
            new_font = " ".join(font_parts)
            self.canvas.itemconfig(local_tk_id, font=new_font)
        elif obj_type == 'image':
            self.canvas.coords(local_tk_id, final_x0, final_y0) # Image anchor is 'nw'
            # Reload image with new dimensions
            img_bytes = obj_data['img_bytes'] # Use original image bytes
            img_pil = Image.open(io.BytesIO(img_bytes))
            
            new_width = int(final_x1 - final_x0)
            new_height = int(final_y1 - final_y0)
            
            if new_width > 0 and new_height > 0: # Prevent resizing to zero
                img_pil = img_pil.resize((new_width, new_height), Image.Resampling.LANCZOS)
            
            img_tk = ImageTk.PhotoImage(img_pil)
            self.canvas.itemconfig(local_tk_id, image=img_tk)
            self.image_references[item_id] = img_tk # Update reference

        elif obj_type == 'triangle':
            # Re-render triangle based on the new bounding box
            mid_x = (final_x0 + final_x1) / 2
            x1_t, y1_t = mid_x, final_y0 # New Apex
            x2_t, y2_t = final_x1, final_y1 # New Bottom Right
            x3_t, y3_t = final_x0, final_y1 # New Bottom Left
            self.canvas.coords(local_tk_id, x1_t, y1_t, x2_t, y2_t, x3_t, y3_t)


        # Update highlight rectangle
        highlight_rect_id = obj_data.get('highlight_rect_id')
        if highlight_rect_id:
            self.canvas.coords(highlight_rect_id, final_x0, final_y0, final_x1, final_y1)

        # Update resize handles (re-draw them)
        self.remove_resize_handles()
        self.draw_resize_handles(item_id)
        
        # Send resize data to server (always send the full bounding box)
        self.send({'type': 'resize', 'data': (item_id, (final_x0, final_y0, final_x1, final_y1))})


    def move_object(self, item_id_to_move, dx, dy):
        """Moves the specified object by the given displacement."""
        obj_data = self.objects.get(item_id_to_move)
        if not obj_data:
            return

        local_tk_id = obj_data.get('local_id')

        self.canvas.move(local_tk_id, dx, dy)
        
        if 'highlight_rect_id' in obj_data:
            self.canvas.move(obj_data['highlight_rect_id'], dx, dy)
        
        # Move resize handles too
        for handle_id in self.resize_handle_ids:
            self.canvas.move(handle_id, dx, dy)
            
        # Send updated position to server
        self.send({'type': 'move', 'data': (item_id_to_move, dx, dy)})

    def reset_board(self):
        """Resets the entire whiteboard."""
        if messagebox.askyesno("Reset Board", "Are you sure you want to clear the entire board? This cannot be undone.", parent=self.master):
            self.canvas.delete('all')
            self.objects.clear()
            self.image_references.clear()
            self.unhighlight_object()
            self.remove_resize_handles()
            self.send({'type': 'reset', 'data': {}}) # Send empty dictionary for data

    def save_canvas(self):
        """Saves the current canvas content as a PNG image."""
        file_path = filedialog.asksaveasfilename(defaultextension=".png",
                                                  filetypes=[("PNG files", "*.png"), ("All files", "*.*")],
                                                  parent=self.master)
        if file_path:
            try:
                # Temporarily remove highlights/handles before saving
                self.remove_resize_handles()
                self.unhighlight_object()

                # Get the bounding box of all canvas items for accurate cropping
                bbox = self.canvas.bbox("all") 
                if bbox: # If there are items on the canvas
                    x0, y0, x1, y1 = bbox
                    # Add a small buffer around the content
                    buffer = 10
                    x0 = max(0, x0 - buffer)
                    y0 = max(0, y0 - buffer)
                    x1 = min(self.canvas.winfo_width(), x1 + buffer)
                    y1 = min(self.canvas.winfo_height(), y1 + buffer)
                else: # If canvas is empty, just save an empty white canvas
                    x0, y0, x1, y1 = 0, 0, self.canvas.winfo_width(), self.canvas.winfo_height()

                ps_file = "temp_canvas_save.ps"
                # Use a specific region for postscript to avoid huge blank areas
                self.canvas.postscript(file=ps_file, colormode='color', x=x0, y=y0, width=x1-x0, height=y1-y0)

                img = Image.open(ps_file)
                img.save(file_path, format="png")
                messagebox.showinfo("Save Canvas", f"Canvas saved successfully to {file_path}", parent=self.master)
                
                # Redraw highlights/handles if an object was selected
                if self.selected_object_id:
                    self.highlight_object(self.selected_object_id)
                    self.draw_resize_handles(self.selected_object_id)

            except Exception as e:
                messagebox.showerror("Save Error", f"Could not save canvas. Ensure Ghostscript is installed and in your system's PATH. Error: {e}", parent=self.master)


    def send_chat(self, event=None):
        """Sends a chat message to the server."""
        msg = self.chat_entry.get()
        if msg:
            # Client's own messages are added directly without prepending name
            self.chat_log.config(state='normal')
            self.chat_log.insert('end', f"You: {msg}\n")
            self.chat_log.config(state='disabled')
            self.chat_log.see('end') # Auto-scroll
            self.send({'type': 'chat', 'data': msg})
            self.chat_entry.delete(0, 'end')

    def send(self, msg):
        """Sends data to the server, prefixed with its length."""
        try:
            serialized_data = pickle.dumps(msg)
            header = struct.pack("!I", len(serialized_data))
            self.client.sendall(header + serialized_data)
        except ConnectionResetError as e:
            print(f"Error sending data: {e}")
            messagebox.showwarning("Network Error", "Failed to send data to server. Connection might be lost.", parent=self.master)
            self.master.after(100, self.master.destroy)
        except Exception as e:
            print(f"Unexpected error sending data: {e}")
            messagebox.showerror("Send Error", f"An unexpected error occurred while sending: {e}", parent=self.master)

    def recv_all(self, sock, n):
        """Helper to ensure all 'n' bytes are received."""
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

    def listen_server(self):
        """Listens for and processes messages from the server."""
        while True:
            try:
                raw_header = self.recv_all(self.client, HEADER_SIZE)
                if not raw_header:
                    print("Server disconnected (header read failed).")
                    self.master.after(100, self.on_server_disconnect) # Use after for UI updates
                    break

                msg_len = struct.unpack("!I", raw_header)[0]

                full_msg = self.recv_all(self.client, msg_len)
                if not full_msg:
                    print("Server disconnected (message read failed).")
                    self.master.after(100, self.on_server_disconnect)
                    break

                msg = pickle.loads(full_msg)
                
                # Schedule GUI updates on the main thread
                if msg['type'] == 'draw':
                    self.master.after(0, self.render_draw, msg['data'])
                elif msg['type'] == 'reset':
                    self.master.after(0, self.perform_reset_client)
                elif msg['type'] == 'chat':
                    self.master.after(0, self.update_chat_log, msg['data'])
                elif msg['type'] == 'move':
                    self.master.after(0, self.perform_move_client, msg['data'])
                elif msg['type'] == 'resize': # Handle new resize message
                    self.master.after(0, self.perform_resize_client, msg['data'])

            except (EOFError, ConnectionResetError) as e:
                print(f"Server disconnected gracefully: {e}")
                self.master.after(100, self.on_server_disconnect)
                break
            except pickle.UnpicklingError as e:
                print(f"Error unpickling data from server: {e}. Data might be corrupted.")
                continue # Try to continue, but corrupted data might cause further issues
            except Exception as e:
                print(f"Unhandled error in listen_server: {e}")
                self.master.after(100, self.on_server_disconnect, f"An unexpected error occurred in client receiver: {e}")
                break
        
        try: # Ensure client socket is closed when listening thread exits
            self.client.shutdown(socket.SHUT_RDWR)
            self.client.close()
        except OSError as e:
            print(f"Error closing client socket: {e}")

    def on_server_disconnect(self, message="Lost connection to the server."):
        """Handles server disconnection by showing a message and closing the app."""
        messagebox.showwarning("Disconnected", message, parent=self.master)
        self.master.destroy()

    def update_chat_log(self, chat_message):
        self.chat_log.config(state='normal')
        self.chat_log.insert('end', f"{chat_message}\n")
        self.chat_log.config(state='disabled')
        self.chat_log.see('end')

    def perform_reset_client(self):
        self.canvas.delete('all')
        self.objects.clear()
        self.image_references.clear()
        self.unhighlight_object()
        self.remove_resize_handles()
        messagebox.showinfo("Board Reset", "The whiteboard has been reset by another user.", parent=self.master)

    def perform_move_client(self, data):
        item_id_to_move, dx, dy = data
        obj_data = self.objects.get(item_id_to_move)
        if obj_data:
            local_tk_id = obj_data.get('local_id')
            if local_tk_id:
                self.canvas.move(local_tk_id, dx, dy)
                if 'highlight_rect_id' in obj_data:
                    self.canvas.move(obj_data['highlight_rect_id'], dx, dy)
                # If this is the currently selected object, move its handles too
                if self.selected_object_id == item_id_to_move:
                    self.remove_resize_handles() # Re-draw for accurate position
                    self.draw_resize_handles(item_id_to_move)


    def perform_resize_client(self, data):
        item_id_to_resize, new_coords_bbox = data # new_coords_bbox is (x0, y0, x1, y1)
        obj_data = self.objects.get(item_id_to_resize)
        if not obj_data:
            print(f"Cannot resize unknown item {item_id_to_resize}")
            return

        local_tk_id = obj_data['local_id']
        obj_type = obj_data['type']
        
        # Apply new coordinates to the local Tkinter object
        if obj_type in ['oval', 'rect', 'rectangle', 'circle', 'square']:
            self.canvas.coords(local_tk_id, *new_coords_bbox)
        elif obj_type == 'text':
            x, y = new_coords_bbox[:2] # Top-left of the new bounding box
            self.canvas.coords(local_tk_id, x, y) # Text position is its anchor (nw)
            
            new_height = abs(new_coords_bbox[3] - new_coords_bbox[1])
            if new_height > 0:
                current_font = self.canvas.itemcget(local_tk_id, 'font')
                font_parts = list(self.master.tk.splitlist(current_font))
                new_font_size = max(8, int(new_height / 1.5)) # Adjust divisor for desired font size scaling
                if len(font_parts) > 1: font_parts[1] = str(new_font_size)
                else: font_parts.insert(1, str(new_font_size))
                new_font = " ".join(font_parts)
                self.canvas.itemconfig(local_tk_id, font=new_font)

        elif obj_type == 'image':
            x, y = new_coords_bbox[:2] # Top-left of the new bounding box
            # Reload image with new dimensions from the *original* img_bytes
            img_bytes = obj_data['img_bytes']
            img_pil = Image.open(io.BytesIO(img_bytes))
            
            new_width = int(new_coords_bbox[2] - new_coords_bbox[0])
            new_height = int(new_coords_bbox[3] - new_coords_bbox[1])
            
            if new_width > 0 and new_height > 0: # Prevent resizing to zero
                img_pil = img_pil.resize((new_width, new_height), Image.Resampling.LANCZOS)
            
            img_tk = ImageTk.PhotoImage(img_pil)
            self.canvas.itemconfig(local_tk_id, image=img_tk)
            self.image_references[item_id_to_resize] = img_tk # Update reference
            self.canvas.coords(local_tk_id, x, y) # Update image position

        elif obj_type == 'triangle':
            # Reconstruct triangle points from new bbox (assumes isosceles for simplicity)
            x0, y0, x1, y1 = new_coords_bbox
            mid_x = (x0 + x1) / 2
            x1_t, y1_t = mid_x, y0 # Apex
            x2_t, y2_t = x1, y1   # Bottom Right
            x3_t, y3_t = x0, y1   # Bottom Left
            self.canvas.coords(local_tk_id, x1_t, y1_t, x2_t, y2_t, x3_t, y3_t)


        # If the resized object is currently selected, update its highlight and handles
        if self.selected_object_id == item_id_to_resize:
            self.unhighlight_object() # Clear old highlight
            self.highlight_object(item_id_to_resize) # Redraw highlight
            self.remove_resize_handles()
            self.draw_resize_handles(item_id_to_resize)

    def render_draw(self, data):
        """Renders drawing commands received from the server."""
        item_type = data[0]
        item_id_from_server = data[-1] # Canonical ID from the originating client

        if item_id_from_server in self.objects:
            # Update existing item if it's already on our canvas
            obj_data = self.objects[item_id_from_server]
            local_tk_id = obj_data['local_id']

            if item_type == 'oval' or item_type == 'circle' or item_type == 'square' or item_type == 'rectangle': # Unified for bbox shapes
                _, x0, y0, x1, y1, color, _ = data
                self.canvas.coords(local_tk_id, x0, y0, x1, y1)
                if item_type in ['oval', 'circle']:
                     self.canvas.itemconfig(local_tk_id, fill=color, outline=color)
                elif item_type in ['rect', 'rectangle', 'square']:
                     self.canvas.itemconfig(local_tk_id, outline=color, width=1)
                     if item_type == 'rect': # Eraser rect
                         self.canvas.itemconfig(local_tk_id, fill=color)
                obj_data.update({'coords': (x0, y0, x1, y1), 'color': color})
            
            elif item_type == 'triangle':
                # Triangle: (type, x1, y1, x2, y2, x3, y3, color, item_id)
                _, x1_t, y1_t, x2_t, y2_t, x3_t, y3_t, color, _ = data
                self.canvas.coords(local_tk_id, x1_t, y1_t, x2_t, y2_t, x3_t, y3_t)
                self.canvas.itemconfig(local_tk_id, outline=color, fill='')
                obj_data.update({'coords': (x1_t, y1_t, x2_t, y2_t, x3_t, y3_t), 'color': color})

            elif item_type == 'text':
                _, x, y, text_content, color, _ = data
                self.canvas.coords(local_tk_id, x, y)
                self.canvas.itemconfig(local_tk_id, text=text_content, fill=color)
                obj_data.update({'coords': (x, y), 'text': text_content, 'color': color})
            elif item_type == 'image':
                _, x, y, img_bytes, _ = data
                img_pil = Image.open(io.BytesIO(img_bytes))
                
                # Check if image dimensions changed and resize
                current_bbox = self.canvas.bbox(local_tk_id)
                new_width = current_bbox[2] - current_bbox[0] if current_bbox else img_pil.width
                new_height = current_bbox[3] - current_bbox[1] if current_bbox else img_pil.height
                
                if new_width > 0 and new_height > 0:
                    img_pil = img_pil.resize((new_width, new_height), Image.Resampling.LANCZOS)
                
                img_tk = ImageTk.PhotoImage(img_pil)
                self.canvas.itemconfig(local_tk_id, image=img_tk)
                self.canvas.coords(local_tk_id, x, y) # Update image position
                self.image_references[item_id_from_server] = img_tk # Update reference
                obj_data.update({'coords': (x, y), 'img_bytes': img_bytes})

        else:
            # Create a new item on the canvas
            local_tk_id = None

            if item_type == 'oval': # Pen/Brush
                _, x0, y0, x1, y1, color, _ = data
                local_tk_id = self.canvas.create_oval(x0, y0, x1, y1, fill=color, outline=color)
                self.objects[item_id_from_server] = {'type': 'oval', 'coords': (x0, y0, x1, y1), 'color': color, 'local_id': local_tk_id}
            elif item_type == 'rect': # Eraser
                _, x0, y0, x1, y1, color, _ = data # Server sends x0,y0,x1,y1 for eraser rects
                local_tk_id = self.canvas.create_rectangle(x0, y0, x1, y1, fill=color, outline=color)
                self.objects[item_id_from_server] = {'type': 'rect', 'coords': (x0, y0, x1, y1), 'color': color, 'local_id': local_tk_id}
            elif item_type == 'rectangle':
                _, x0, y0, x1, y1, color, _ = data
                local_tk_id = self.canvas.create_rectangle(x0, y0, x1, y1, outline=color, width=1)
                self.objects[item_id_from_server] = {'type': 'rectangle', 'coords': (x0, y0, x1, y1), 'color': color, 'local_id': local_tk_id}
            elif item_type == 'circle':
                _, x0, y0, x1, y1, color, _ = data
                local_tk_id = self.canvas.create_oval(x0, y0, x1, y1, outline=color, width=1)
                self.objects[item_id_from_server] = {'type': 'circle', 'coords': (x0, y0, x1, y1), 'color': color, 'local_id': local_tk_id}
            elif item_type == 'square':
                _, x0, y0, x1, y1, color, _ = data
                local_tk_id = self.canvas.create_rectangle(x0, y0, x1, y1, outline=color, width=1)
                self.objects[item_id_from_server] = {'type': 'square', 'coords': (x0, y0, x1, y1), 'color': color, 'local_id': local_tk_id}
            elif item_type == 'triangle':
                _, x1_t, y1_t, x2_t, y2_t, x3_t, y3_t, color, _ = data
                local_tk_id = self.canvas.create_polygon(x1_t, y1_t, x2_t, y2_t, x3_t, y3_t, outline=color, fill='', width=1)
                self.objects[item_id_from_server] = {'type': 'triangle', 'coords': (x1_t, y1_t, x2_t, y2_t, x3_t, y3_t), 'color': color, 'local_id': local_tk_id}

            elif item_type == 'text':
                _, x, y, text_content, color, _ = data
                local_tk_id = self.canvas.create_text(x, y, text=text_content, fill=color, anchor='nw', font=('Arial', 16))
                self.objects[item_id_from_server] = {'type': 'text', 'coords': (x, y), 'text': text_content, 'color': color, 'local_id': local_tk_id}
            elif item_type == 'image':
                _, x, y, img_bytes, _ = data
                img_pil = Image.open(io.BytesIO(img_bytes))
                img_tk = ImageTk.PhotoImage(img_pil)
                local_tk_id = self.canvas.create_image(x, y, anchor='nw', image=img_tk)
                self.image_references[item_id_from_server] = img_tk
                self.objects[item_id_from_server] = {'type': 'image', 'coords': (x, y), 'img_bytes': img_bytes, 'local_id': local_tk_id}

    def on_closing(self):
        """Handle window closing event."""
        if messagebox.askokcancel("Quit", "Do you want to quit?", parent=self.master):
            try:
                # Attempt to gracefully close socket
                self.client.shutdown(socket.SHUT_RDWR)
                self.client.close()
            except OSError as e:
                print(f"Error during socket shutdown/close: {e}")
            self.master.destroy()

if __name__ == '__main__':
    root = tk.Tk()
    app = WhiteboardClient(root)
    root.mainloop()