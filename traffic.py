"""
Smart Traffic Management System for Raspberry Pi
Features:
- Real-time traffic density detection using IR sensors/camera
- Dynamic signal timing adjustment
- Emergency vehicle detection and green corridor
- Cloud-based monitoring dashboard
- Traffic data analytics
"""

import RPi.GPIO as GPIO
import time
import cv2
import numpy as np
from datetime import datetime
import json
import requests
from threading import Thread
import os

# GPIO Pin Configuration for 4-way intersection
# Traffic Lights: [Red, Yellow, Green]
LANE_1 = {'red': 17, 'yellow': 27, 'green': 22, 'sensor': 5}   # North
LANE_2 = {'red': 23, 'yellow': 24, 'green': 25, 'sensor': 6}   # South
LANE_3 = {'red': 12, 'yellow': 16, 'green': 20, 'sensor': 13}  # East
LANE_4 = {'red': 21, 'yellow': 26, 'green': 19, 'sensor': 18}  # West

EMERGENCY_SENSOR = 4  # Emergency vehicle detection
BUZZER = 15

# Traffic Signal Timing (in seconds)
MIN_GREEN_TIME = 10
MAX_GREEN_TIME = 60
YELLOW_TIME = 3
ALL_RED_TIME = 2

# Cloud Configuration (Firebase/AWS)
CLOUD_URL = "https://your-firebase-url.firebaseio.com/traffic.json"
ENABLE_CLOUD = False
ENABLE_CAMERA = False  # Set True to use camera-based detection

class SmartTrafficSystem:
    def __init__(self):
        self.lanes = [LANE_1, LANE_2, LANE_3, LANE_4]
        self.lane_names = ['North', 'South', 'East', 'West']
        self.traffic_density = [0, 0, 0, 0]  # Vehicle count per lane
        self.current_green_lane = 0
        self.emergency_mode = False
        self.camera = None
        self.setup_gpio()
        if ENABLE_CAMERA:
            self.setup_camera()
        
    def setup_gpio(self):
        """Initialize GPIO pins"""
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        
        # Setup traffic lights for all lanes
        for lane in self.lanes:
            GPIO.setup(lane['red'], GPIO.OUT)
            GPIO.setup(lane['yellow'], GPIO.OUT)
            GPIO.setup(lane['green'], GPIO.OUT)
            GPIO.setup(lane['sensor'], GPIO.IN, pull_up_down=GPIO.PUD_UP)
        
        # Setup emergency sensor and buzzer
        GPIO.setup(EMERGENCY_SENSOR, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        GPIO.setup(BUZZER, GPIO.OUT)
        
        # Initialize all lights to red
        self.all_red()
        print("✓ GPIO Setup Complete!")
    
    def setup_camera(self):
        """Initialize camera for vehicle detection"""
        try:
            self.camera = cv2.VideoCapture(0)
            self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            print("✓ Camera initialized successfully!")
        except Exception as e:
            print(f"✗ Camera initialization failed: {e}")
            self.camera = None
    
    def set_signal(self, lane_index, color):
        """Set traffic signal for a specific lane"""
        lane = self.lanes[lane_index]
        
        # Turn off all lights first
        GPIO.output(lane['red'], GPIO.LOW)
        GPIO.output(lane['yellow'], GPIO.LOW)
        GPIO.output(lane['green'], GPIO.LOW)
        
        # Turn on specified color
        if color == 'red':
            GPIO.output(lane['red'], GPIO.HIGH)
        elif color == 'yellow':
            GPIO.output(lane['yellow'], GPIO.HIGH)
        elif color == 'green':
            GPIO.output(lane['green'], GPIO.HIGH)
    
    def all_red(self):
        """Set all lanes to red"""
        for i in range(4):
            self.set_signal(i, 'red')
    
    def read_ir_sensors(self):
        """Read traffic density from IR sensors"""
        for i, lane in enumerate(self.lanes):
            # IR sensor outputs LOW when vehicle detected
            vehicle_detected = not GPIO.input(lane['sensor'])
            if vehicle_detected:
                self.traffic_density[i] += 1
            else:
                # Decay density over time if no vehicles
                if self.traffic_density[i] > 0:
                    self.traffic_density[i] = max(0, self.traffic_density[i] - 0.5)
    
    def detect_vehicles_camera(self):
        """Detect vehicles using OpenCV (camera-based)"""
        if not self.camera or not ENABLE_CAMERA:
            return
        
        ret, frame = self.camera.read()
        if not ret:
            return
        
        # Simple vehicle detection using background subtraction
        # In production, use YOLO or Haar Cascade for better accuracy
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        
        # Divide frame into 4 regions (one per lane)
        height, width = frame.shape[:2]
        regions = [
            blur[0:height//2, 0:width//2],           # North
            blur[height//2:height, 0:width//2],      # South
            blur[0:height//2, width//2:width],       # East
            blur[height//2:height, width//2:width]   # West
        ]
        
        for i, region in enumerate(regions):
            # Count bright spots (vehicles) using threshold
            _, thresh = cv2.threshold(region, 200, 255, cv2.THRESH_BINARY)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            self.traffic_density[i] = len([c for c in contours if cv2.contourArea(c) > 500])
    
    def calculate_green_time(self, lane_index):
        """Calculate optimal green light duration based on density"""
        density = self.traffic_density[lane_index]
        
        # Dynamic timing: more vehicles = longer green time
        if density <= 2:
            return MIN_GREEN_TIME
        elif density <= 5:
            return 20
        elif density <= 10:
            return 35
        else:
            return MAX_GREEN_TIME
    
    def check_emergency_vehicle(self):
        """Detect emergency vehicle and activate green corridor"""
        emergency_detected = not GPIO.input(EMERGENCY_SENSOR)
        
        if emergency_detected and not self.emergency_mode:
            self.emergency_mode = True
            print("\n🚨 EMERGENCY VEHICLE DETECTED! 🚨")
            self.activate_emergency_corridor()
            return True
        elif not emergency_detected and self.emergency_mode:
            self.emergency_mode = False
            print("✓ Emergency vehicle cleared.")
        
        return False
    
    def activate_emergency_corridor(self):
        """Create green corridor for emergency vehicle"""
        # Sound buzzer alert
        for _ in range(3):
            GPIO.output(BUZZER, GPIO.HIGH)
            time.sleep(0.3)
            GPIO.output(BUZZER, GPIO.LOW)
            time.sleep(0.2)
        
        # Find lane with emergency vehicle (highest priority)
        emergency_lane = self.traffic_density.index(max(self.traffic_density))
        
        # Set all lanes to red except emergency lane
        self.all_red()
        time.sleep(ALL_RED_TIME)
        
        # Green signal for emergency lane
        self.set_signal(emergency_lane, 'green')
        print(f"✓ Green corridor activated for {self.lane_names[emergency_lane]} lane")
        
        time.sleep(15)  # Keep green for 15 seconds
        self.set_signal(emergency_lane, 'red')
    
    def display_status(self):
        """Display current traffic status"""
        print("\n" + "="*60)
        print(f"SMART TRAFFIC MANAGEMENT SYSTEM")
        print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*60)
        
        for i, name in enumerate(self.lane_names):
            status = "🟢 GREEN" if i == self.current_green_lane else "🔴 RED"
            density = int(self.traffic_density[i])
            print(f"{name:10} | Density: {density:2} vehicles | Signal: {status}")
        
        if self.emergency_mode:
            print("\n⚠️  EMERGENCY MODE ACTIVE ⚠️")
        
        print("="*60 + "\n")
    
    def upload_to_cloud(self):
        """Upload traffic data to cloud for monitoring"""
        if not ENABLE_CLOUD:
            return
        
        data = {
            "timestamp": datetime.now().isoformat(),
            "lanes": [
                {
                    "name": self.lane_names[i],
                    "density": int(self.traffic_density[i]),
                    "signal": "green" if i == self.current_green_lane else "red"
                }
                for i in range(4)
            ],
            "emergency_mode": self.emergency_mode,
            "current_green": self.lane_names[self.current_green_lane]
        }
        
        try:
            response = requests.put(CLOUD_URL, json=data)
            if response.status_code == 200:
                print("✓ Data uploaded to cloud")
        except Exception as e:
            print(f"✗ Cloud upload failed: {e}")
    
    def run_traffic_cycle(self):
        """Execute one complete traffic light cycle"""
        # Check for emergency vehicle first
        if self.check_emergency_vehicle():
            return
        
        # Collect traffic data
        self.read_ir_sensors()
        if ENABLE_CAMERA:
            self.detect_vehicles_camera()
        
        # Find lane with highest traffic density
        max_density_lane = self.traffic_density.index(max(self.traffic_density))
        
        # If current lane still has traffic, continue; otherwise switch
        if self.traffic_density[self.current_green_lane] < 2:
            self.current_green_lane = max_density_lane
        
        # Display current status
        self.display_status()
        
        # Signal control sequence
        # 1. Yellow for current green lane
        self.set_signal(self.current_green_lane, 'yellow')
        print(f"⚠️  {self.lane_names[self.current_green_lane]}: YELLOW")
        time.sleep(YELLOW_TIME)
        
        # 2. All red for safety
        self.all_red()
        print("🔴 All lanes: RED (safety buffer)")
        time.sleep(ALL_RED_TIME)
        
        # 3. Green for selected lane
        green_duration = self.calculate_green_time(self.current_green_lane)
        self.set_signal(self.current_green_lane, 'green')
        print(f"🟢 {self.lane_names[self.current_green_lane]}: GREEN for {green_duration}s")
        
        # Keep green for calculated duration
        time.sleep(green_duration)
        
        # Upload data to cloud
        self.upload_to_cloud()
    
    def run(self):
        """Main system loop"""
        print("\n" + "="*60)
        print("SMART TRAFFIC MANAGEMENT SYSTEM STARTED")
        print("="*60)
        print("Features:")
        print("✓ Dynamic signal timing based on traffic density")
        print("✓ Emergency vehicle detection and green corridor")
        print("✓ Real-time traffic monitoring")
        print("✓ Cloud integration for authorities")
        print("\nPress Ctrl+C to stop\n")
        
        try:
            while True:
                self.run_traffic_cycle()
                
        except KeyboardInterrupt:
            print("\n\nShutting down Smart Traffic Management System...")
            self.cleanup()
    
    def cleanup(self):
        """Clean up resources"""
        self.all_red()
        if self.camera:
            self.camera.release()
        GPIO.cleanup()
        cv2.destroyAllWindows()
        print("✓ System stopped. Resources cleaned up.")


# Main execution
if __name__ == "__main__":
    print("""
    ╔═══════════════════════════════════════════════════════╗
    ║   SMART TRAFFIC MANAGEMENT SYSTEM                     ║
    ║   B.Tech AI & Data Science - Semester 3               ║
    ║   Chandigarh Engineering College                      ║
    ╚═══════════════════════════════════════════════════════╝
    """)
    
    # Create and run the traffic management system
    traffic_system = SmartTrafficSystem()
    traffic_system.run()