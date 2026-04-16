import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import math
from svgpathtools import svg2paths

class SVGItem:
    def __init__(self, paths, orig_w, orig_h, raw_xmin, raw_ymin):
        self.paths = paths
        self.orig_w = orig_w
        self.orig_h = orig_h
        self.raw_xmin = raw_xmin
        self.raw_ymin = raw_ymin
        
        self.x = 20.0
        self.y = 20.0
        self.w = orig_w
        self.h = orig_h
        self.rotation = 0.0 

class PlotterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("MK4S Pen Plotter Ultimate")
        
        # --- Physical Printer Constants ---
        self.BED_W = 250.0
        self.BED_H = 210.0
        
        # --- View Transform Variables ---
        self.view_zoom = 2.5     
        self.view_pan_x = 20.0   
        self.view_pan_y = 20.0
        
        self.svgs = []
        self.selected_svg = None
        
        # --- UI State Variables ---
        self.unit_var = tk.StringVar(value="mm")
        self.paper_preset_var = tk.StringVar(value="Letter (8.5x11 in)")
        self.paper_orientation = tk.StringVar(value="Portrait")
        
        self.paper_x = tk.DoubleVar(value=0.0)
        self.paper_y = tk.DoubleVar(value=0.0)
        self.paper_w = tk.DoubleVar(value=215.9) 
        self.paper_h = tk.DoubleVar(value=279.4) 
        
        self.ui_svg_w = tk.DoubleVar(value=0.0)
        self.ui_svg_h = tk.DoubleVar(value=0.0)
        self.ui_svg_rot = tk.DoubleVar(value=0.0)
        
        self.offset_x = tk.DoubleVar(value=35.0)  
        self.offset_y = tk.DoubleVar(value=-10.0) 
        self.z_calib = tk.DoubleVar(value=10.0)   
        self.z_pressure = tk.DoubleVar(value=1.0) 

        # Live update canvas on offset changes
        self.offset_x.trace_add("write", lambda *args: self._draw_canvas())
        self.offset_y.trace_add("write", lambda *args: self._draw_canvas())

        self.dragging = None
        self.panning = False
        self.drag_start_x = 0
        self.drag_start_y = 0

        self._build_gui()
        self._draw_canvas()

    def to_mm(self, val):
        unit = self.unit_var.get()
        if unit == "inches": return val * 25.4
        if unit == "cm": return val * 10.0
        return val

    def from_mm(self, val):
        unit = self.unit_var.get()
        if unit == "inches": return val / 25.4
        if unit == "cm": return val / 10.0
        return val

    def to_screen(self, real_x, real_y):
        screen_x = (real_x + self.view_pan_x) * self.view_zoom
        screen_y = (self.BED_H - real_y + self.view_pan_y) * self.view_zoom
        return screen_x, screen_y

    def _build_gui(self):
        left_frame = tk.Frame(self.root, padx=10, pady=10)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        toolbar = tk.Frame(left_frame)
        toolbar.pack(fill=tk.X, pady=(0, 5))
        tk.Label(toolbar, text="Virtual Workspace", font=("Arial", 12, "bold")).pack(side=tk.LEFT)
        tk.Button(toolbar, text="Reset View", command=self.reset_view).pack(side=tk.RIGHT, padx=2)
        tk.Button(toolbar, text="Zoom Out (-)", command=self.zoom_out).pack(side=tk.RIGHT, padx=2)
        tk.Button(toolbar, text="Zoom In (+)", command=self.zoom_in).pack(side=tk.RIGHT, padx=2)

        self.canvas = tk.Canvas(left_frame, width=750, height=600, bg="#e0e0e0", highlightthickness=1, highlightbackground="black")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        self.canvas.bind("<ButtonPress-1>", self._on_click)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        
        self.canvas.bind("<ButtonPress-3>", self._on_pan_click)
        self.canvas.bind("<B3-Motion>", self._on_pan_drag)
        self.canvas.bind("<ButtonRelease-3>", self._on_pan_release)
        self.canvas.bind("<ButtonPress-2>", self._on_pan_click)
        self.canvas.bind("<B2-Motion>", self._on_pan_drag)
        self.canvas.bind("<ButtonRelease-2>", self._on_pan_release)
        
        tk.Label(left_frame, text="Left-Click & Drag: Move Objects | Right-Click & Drag: Pan | Orange box = Out of bounds", fg="gray").pack(pady=5)

        right_frame = tk.Frame(self.root, padx=10, pady=10)
        right_frame.pack(side=tk.RIGHT, fill=tk.Y)
        
        lf_paper = tk.LabelFrame(right_frame, text="Workspace Setup", padx=5, pady=5)
        lf_paper.pack(fill=tk.X, pady=5)
        tk.Label(lf_paper, text="Units:").grid(row=0, column=0, sticky="e")
        ttk.Combobox(lf_paper, textvariable=self.unit_var, values=["mm", "cm", "inches"], state="readonly", width=10).grid(row=0, column=1, sticky="w")
        self.unit_var.trace_add("write", lambda *args: self._update_ui_fields())

        tk.Label(lf_paper, text="Size:").grid(row=1, column=0, sticky="e")
        ttk.Combobox(lf_paper, textvariable=self.paper_preset_var, values=["Letter (8.5x11 in)", "A4 (210x297 mm)", "Index Card (3x5 in)", "Custom"], state="readonly", width=16).grid(row=1, column=1, sticky="w")
        self.paper_preset_var.trace_add("write", self._apply_paper_preset)
        tk.Button(lf_paper, text="Toggle Portrait/Landscape", command=self._toggle_orientation).grid(row=2, column=0, columnspan=2, pady=5)

        tk.Button(right_frame, text="Load SVG File", command=self.load_svg, bg="#cccccc").pack(fill=tk.X, pady=5)
        
        self.lf_svg = tk.LabelFrame(right_frame, text="Selected SVG Tools", padx=5, pady=5)
        self.lf_svg.pack(fill=tk.X, pady=5)
        tk.Label(self.lf_svg, text="Width:").grid(row=0, column=0, sticky="e")
        tk.Entry(self.lf_svg, textvariable=self.ui_svg_w, width=8).grid(row=0, column=1)
        tk.Label(self.lf_svg, text="Height:").grid(row=1, column=0, sticky="e")
        tk.Entry(self.lf_svg, textvariable=self.ui_svg_h, width=8).grid(row=1, column=1)
        tk.Label(self.lf_svg, text="Rotation (°):").grid(row=2, column=0, sticky="e")
        tk.Entry(self.lf_svg, textvariable=self.ui_svg_rot, width=8).grid(row=2, column=1)
        
        frame_rot = tk.Frame(self.lf_svg)
        frame_rot.grid(row=3, column=0, columnspan=2, pady=2)
        tk.Button(frame_rot, text="-90°", command=lambda: self._rotate_svg(-90)).pack(side=tk.LEFT, padx=2)
        tk.Button(frame_rot, text="+90°", command=lambda: self._rotate_svg(90)).pack(side=tk.LEFT, padx=2)
        tk.Button(self.lf_svg, text="Apply Values", command=self._apply_svg_transforms).grid(row=4, column=0, columnspan=2, pady=5)
        
        frame_cen = tk.Frame(self.lf_svg)
        frame_cen.grid(row=5, column=0, columnspan=2, pady=2)
        tk.Button(frame_cen, text="Center X", command=lambda: self._center_active_svg('x')).pack(side=tk.LEFT, padx=2)
        tk.Button(frame_cen, text="Center Y", command=lambda: self._center_active_svg('y')).pack(side=tk.LEFT, padx=2)
        tk.Button(frame_cen, text="Both", command=lambda: self._center_active_svg('both')).pack(side=tk.LEFT, padx=2)
        
        tk.Button(self.lf_svg, text="Delete Selected", command=self._delete_svg, fg="red").grid(row=6, column=0, columnspan=2, pady=5)

        lf_off = tk.LabelFrame(right_frame, text="Printer Hardware (mm)", padx=5, pady=5)
        lf_off.pack(fill=tk.X, pady=5)
        tk.Label(lf_off, text="Pen Offset X:").grid(row=0, column=0, sticky="e")
        tk.Entry(lf_off, textvariable=self.offset_x, width=8).grid(row=0, column=1)
        tk.Label(lf_off, text="Pen Offset Y:").grid(row=1, column=0, sticky="e")
        tk.Entry(lf_off, textvariable=self.offset_y, width=8).grid(row=1, column=1)
        tk.Label(lf_off, text="Z Pause Height:").grid(row=2, column=0, sticky="e")
        tk.Entry(lf_off, textvariable=self.z_calib, width=8).grid(row=2, column=1)
        tk.Label(lf_off, text="Z Pen Pressure:").grid(row=3, column=0, sticky="e")
        tk.Entry(lf_off, textvariable=self.z_pressure, width=8).grid(row=3, column=1)

        tk.Button(right_frame, text="Generate G-Code", command=self.generate_gcode, bg="#4CAF50", fg="white", font=("Arial", 10, "bold")).pack(fill=tk.X, pady=20)

    def zoom_in(self):
        self.view_zoom *= 1.2
        self._draw_canvas()

    def zoom_out(self):
        self.view_zoom /= 1.2
        self._draw_canvas()

    def reset_view(self):
        self.view_zoom = 2.5
        self.view_pan_x = 20.0
        self.view_pan_y = 20.0
        self._draw_canvas()

    def _apply_paper_preset(self, *args):
        preset = self.paper_preset_var.get()
        if "Letter" in preset:
            self.paper_w.set(215.9); self.paper_h.set(279.4)
        elif "A4" in preset:
            self.paper_w.set(210.0); self.paper_h.set(297.0)
        elif "Index" in preset:
            self.paper_w.set(76.2); self.paper_h.set(127.0)
        
        if self.paper_orientation.get() == "Landscape":
            w = self.paper_w.get()
            self.paper_w.set(self.paper_h.get())
            self.paper_h.set(w)
        self._draw_canvas()

    def _toggle_orientation(self):
        self.paper_orientation.set("Landscape" if self.paper_orientation.get() == "Portrait" else "Portrait")
        w = self.paper_w.get()
        self.paper_w.set(self.paper_h.get())
        self.paper_h.set(w)
        self._draw_canvas()

    def _update_ui_fields(self):
        if self.selected_svg:
            self.ui_svg_w.set(round(self.from_mm(self.selected_svg.w), 2))
            self.ui_svg_h.set(round(self.from_mm(self.selected_svg.h), 2))
            self.ui_svg_rot.set(self.selected_svg.rotation)

    def _apply_svg_transforms(self):
        if not self.selected_svg: return
        self.selected_svg.w = self.to_mm(self.ui_svg_w.get())
        self.selected_svg.h = self.to_mm(self.ui_svg_h.get())
        self.selected_svg.rotation = float(self.ui_svg_rot.get()) % 360
        self._draw_canvas()

    def _rotate_svg(self, deg):
        if not self.selected_svg: return
        self.selected_svg.rotation = (self.selected_svg.rotation + deg) % 360
        self._update_ui_fields()
        self._draw_canvas()

    def _center_active_svg(self, axis='both'):
        if not self.selected_svg: return
        if axis in ['x', 'both']:
            self.selected_svg.x = self.paper_x.get() + (self.paper_w.get() - self.selected_svg.w) / 2
        if axis in ['y', 'both']:
            self.selected_svg.y = self.paper_y.get() + (self.paper_h.get() - self.selected_svg.h) / 2
        self._draw_canvas()

    def _delete_svg(self):
        if self.selected_svg in self.svgs:
            self.svgs.remove(self.selected_svg)
            self.selected_svg = None
            self._draw_canvas()

    def load_svg(self):
        filepath = filedialog.askopenfilename(filetypes=[("SVG Files", "*.svg")])
        if not filepath: return
        
        try:
            paths, _ = svg2paths(filepath)
            if not paths: return
            
            xmin, xmax, ymin, ymax = float('inf'), float('-inf'), float('inf'), float('-inf')
            for path in paths:
                if len(path) == 0: continue
                pxmin, pxmax, pymin, pymax = path.bbox()
                xmin, xmax, ymin, ymax = min(xmin, pxmin), max(xmax, pxmax), min(ymin, pymin), max(ymax, pymax)

            orig_w = xmax - xmin
            orig_h = ymax - ymin
            new_svg = SVGItem(paths, orig_w, orig_h, xmin, ymin)
            
            if orig_w > self.paper_w.get() or orig_h > self.paper_h.get():
                scale = min((self.paper_w.get() * 0.8) / orig_w, (self.paper_h.get() * 0.8) / orig_h)
                new_svg.w = orig_w * scale
                new_svg.h = orig_h * scale
            
            self.svgs.append(new_svg)
            self.selected_svg = new_svg
            self._center_active_svg('both')
            self._update_ui_fields()
            self._draw_canvas()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load SVG:\n{str(e)}")

    def _rotate_point(self, x, y, cx, cy, angle_deg):
        rad = math.radians(angle_deg)
        nx = cx + (x - cx) * math.cos(rad) - (y - cy) * math.sin(rad)
        ny = cy + (x - cx) * math.sin(rad) + (y - cy) * math.cos(rad)
        return nx, ny

    def _draw_canvas(self):
        self.canvas.delete("all")
        
        for i in range(0, int(self.BED_W)+1, 10):
            sx1, sy1 = self.to_screen(i, 0)
            sx2, sy2 = self.to_screen(i, self.BED_H)
            self.canvas.create_line(sx1, sy1, sx2, sy2, fill="#ffffff")
        for i in range(0, int(self.BED_H)+1, 10):
            sx1, sy1 = self.to_screen(0, i)
            sx2, sy2 = self.to_screen(self.BED_W, i)
            self.canvas.create_line(sx1, sy1, sx2, sy2, fill="#ffffff")

        bx1, by1 = self.to_screen(0, self.BED_H)
        bx2, by2 = self.to_screen(self.BED_W, 0)
        self.canvas.create_rectangle(bx1, by1, bx2, by2, outline="#444444", width=2)

        px1, py1 = self.to_screen(self.paper_x.get(), self.paper_y.get() + self.paper_h.get())
        px2, py2 = self.to_screen(self.paper_x.get() + self.paper_w.get(), self.paper_y.get())
        self.canvas.create_rectangle(px1, py1, px2, py2, fill="#ffffff", outline="#999999", width=2, tags="paper")

        try:
            pen_off_x = float(self.offset_x.get())
            pen_off_y = float(self.offset_y.get())
        except ValueError:
            pen_off_x, pen_off_y = 0.0, 0.0

        for idx, svg in enumerate(self.svgs):
            center_x = svg.x + (svg.w / 2)
            center_y = svg.y + (svg.h / 2)
            
            corners_real = [(svg.x, svg.y + svg.h), (svg.x + svg.w, svg.y + svg.h), (svg.x + svg.w, svg.y), (svg.x, svg.y)]
            rotated_real = [self._rotate_point(cx, cy, center_x, center_y, -svg.rotation) for cx, cy in corners_real]
            
            # --- FIXED: Check Out of Bounds based on hardware offset ---
            is_oob = False
            for rx, ry in rotated_real:
                nx = rx - pen_off_x
                ny = ry - pen_off_y
                if nx < 0 or nx > self.BED_W or ny < 0 or ny > self.BED_H:
                    is_oob = True

            if is_oob:
                color = "#ff9900" # Orange = Out of Bounds Warning
            elif svg == self.selected_svg:
                color = "#ff0000" # Red = Selected
            else:
                color = "#0066cc" # Blue = Safe
            
            screen_corners = [self.to_screen(rx, ry) for rx, ry in rotated_real]
            flat_corners = [coord for pt in screen_corners for coord in pt]
            
            self.canvas.create_polygon(flat_corners, fill="", outline=color, width=2, dash=(4,4), tags=("svg", f"svg_{idx}"))

            scale_x = svg.w / svg.orig_w
            scale_y = svg.h / svg.orig_h
            max_scale = max(scale_x, scale_y)
            
            for path in svg.paths:
                if len(path) == 0: continue
                points = []
                
                physical_length = path.length() * max_scale
                num_samples = max(10, int(math.ceil(physical_length / 0.5))) 
                
                for i in range(num_samples + 1): 
                    pt = path.point(i/num_samples)
                    ink_x = svg.x + ((pt.real - svg.raw_xmin) * scale_x)
                    ink_y = svg.y + svg.h - ((pt.imag - svg.raw_ymin) * scale_y)
                    rot_x, rot_y = self._rotate_point(ink_x, ink_y, center_x, center_y, -svg.rotation)
                    sx, sy = self.to_screen(rot_x, rot_y)
                    points.extend([sx, sy])
                if len(points) >= 4:
                    self.canvas.create_line(points, fill=color, tags=("svg", f"svg_{idx}"))

    def _on_click(self, event):
        items = self.canvas.find_withtag("current")
        if not items: return
        
        tags = self.canvas.gettags(items[0])
        if "paper" in tags:
            self.selected_svg = None
            self.dragging = "paper"
        elif "svg" in tags:
            for t in tags:
                if t.startswith("svg_"):
                    idx = int(t.split("_")[1])
                    self.selected_svg = self.svgs[idx]
                    self.dragging = "svg"
                    self._update_ui_fields()
                    break
        
        self._draw_canvas()
        self.drag_start_x = event.x
        self.drag_start_y = event.y

    def _on_drag(self, event):
        if not self.dragging: return
        dx = (event.x - self.drag_start_x) / self.view_zoom
        dy = -(event.y - self.drag_start_y) / self.view_zoom 

        if self.dragging == "paper":
            self.paper_x.set(self.paper_x.get() + dx)
            self.paper_y.set(self.paper_y.get() + dy)
        elif self.dragging == "svg" and self.selected_svg:
            self.selected_svg.x += dx
            self.selected_svg.y += dy

        self.drag_start_x = event.x
        self.drag_start_y = event.y
        self._draw_canvas()

    def _on_release(self, event):
        self.dragging = None

    def _on_pan_click(self, event):
        self.panning = True
        self.drag_start_x = event.x
        self.drag_start_y = event.y

    def _on_pan_drag(self, event):
        if not self.panning: return
        dx = (event.x - self.drag_start_x) / self.view_zoom
        dy = (event.y - self.drag_start_y) / self.view_zoom 
        
        self.view_pan_x += dx
        self.view_pan_y += dy 
        
        self.drag_start_x = event.x
        self.drag_start_y = event.y
        self._draw_canvas()

    def _on_pan_release(self, event):
        self.panning = False

    def generate_gcode(self):
        if not self.svgs:
            messagebox.showwarning("Warning", "Please load at least one SVG.")
            return

        out_path = filedialog.asksaveasfilename(defaultextension=".gcode", filetypes=[("G-Code", "*.gcode")], initialfile="plot.gcode")
        if not out_path: return

        z_cal = self.z_calib.get()          
        z_draw = z_cal - self.z_pressure.get() 
        z_travel = z_cal + 5.0              
        speed_travel = 6000
        speed_draw = 3000

        gcode = []
        gcode.append("; --- MK4S MULTI-SVG PLOTTER GCODE ---")
        gcode.append("G21 ; Set units to millimeters")
        gcode.append("G90 ; Use absolute coordinates")
        gcode.append("M104 S0 ; Extruder off")
        gcode.append("M140 S0 ; Bed off")
        gcode.append("G28 ; Home axes")
        gcode.append(f"G1 Z{z_cal} F{speed_travel}")
        gcode.append("M117 Insert Pen & Touch Paper")
        gcode.append("M0 Insert pen, gently touch paper, and tighten mount. Click knob to continue.")
        gcode.append(f"G1 Z{z_travel} F{speed_travel}")

        pen_off_x = self.offset_x.get()
        pen_off_y = self.offset_y.get()

        for svg in self.svgs:
            scale_x = svg.w / svg.orig_w
            scale_y = svg.h / svg.orig_h
            max_scale = max(scale_x, scale_y)
            
            cx = svg.x + (svg.w / 2)
            cy = svg.y + (svg.h / 2)

            for path in svg.paths:
                if len(path) == 0: continue
                
                physical_length = path.length() * max_scale
                num_segments = max(2, int(math.ceil(physical_length / 0.1)))
                
                for i in range(num_segments + 1):
                    fraction = i / num_segments
                    point = path.point(fraction)
                    
                    ink_x = ((point.real - svg.raw_xmin) * scale_x) + svg.x
                    ink_y = svg.y + svg.h - ((point.imag - svg.raw_ymin) * scale_y)
                    rot_ink_x, rot_ink_y = self._rotate_point(ink_x, ink_y, cx, cy, svg.rotation)

                    nozzle_x = rot_ink_x - pen_off_x
                    nozzle_y = rot_ink_y - pen_off_y

                    nozzle_x = max(0, min(self.BED_W, nozzle_x))
                    nozzle_y = max(0, min(self.BED_H, nozzle_y))

                    if i == 0:
                        gcode.append(f"G1 X{nozzle_x:.3f} Y{nozzle_y:.3f} F{speed_travel}")
                        gcode.append(f"G1 Z{z_draw:.3f} F{speed_draw/2}")
                        gcode.append("G4 P200 ; Settle pen down") # --- FIXED: Dwell Time
                    else:
                        gcode.append(f"G1 X{nozzle_x:.3f} Y{nozzle_y:.3f} F{speed_draw}")
                
                gcode.append("G4 P200 ; Settle pen before lift") # --- FIXED: Dwell Time
                gcode.append(f"G1 Z{z_travel:.3f} F{speed_travel}")

        gcode.append(f"G1 Z{z_travel + 20} F{speed_travel}")
        gcode.append(f"G1 X0 Y210 F{speed_travel}") 
        gcode.append("M84 ; Disable motors")
        
        gcode.append("; prusaslicer_config = begin")
        gcode.append(f"; bed_shape = 0x0,{self.BED_W}x0,{self.BED_W}x{self.BED_H},0x{self.BED_H}")
        gcode.append("; prusaslicer_config = end")

        with open(out_path, 'w') as f:
            f.write("\n".join(gcode))
        
        messagebox.showinfo("Done", f"G-Code successfully saved to:\n{out_path}")

if __name__ == "__main__":
    root = tk.Tk()
    app = PlotterApp(root)
    root.mainloop()