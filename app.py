cat > app.py << 'EOF'
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime, timedelta
import pytz
from geopy.geocoders import Nominatim
from timezonefinder import TimezoneFinder
from fpdf import FPDF
import json
import os

# Page config
st.set_page_config(
    page_title="TimeShift Buddy 🕒",
    page_icon="⏰",
    layout="wide"
)

# Initialize geocoder and timezone finder
@st.cache_resource
def get_geocoder():
    return Nominatim(user_agent="timeshift_buddy")

@st.cache_resource
def get_timezone_finder():
    return TimezoneFinder()

# Load pre-built timezone data (fallback if API fails)
def load_timezone_data():
    if os.path.exists('data/timezones.json'):
        with open('data/timezones.json', 'r') as f:
            return json.load(f)
    return {}

def get_timezone(city):
    """Get timezone for a city using API with fallback to pre-built data"""
    timezone_data = load_timezone_data()
    
    # Try pre-built data first
    city_lower = city.lower().strip()
    if city_lower in timezone_data:
        return timezone_data[city_lower]
    
    # Use API if not found
    geolocator = get_geocoder()
    location = geolocator.geocode(city)
    if location:
        tf = get_timezone_finder()
        timezone_str = tf.timezone_at(lat=location.latitude, lng=location.longitude)
        return timezone_str
    
    return None

def calculate_time_shift(origin_tz, dest_tz, departure_date, home_bedtime, home_wake_time):
    """Calculate time difference and adjustment plan"""
    origin = pytz.timezone(origin_tz)
    dest = pytz.timezone(dest_tz)
    
    # Calculate time difference
    departure_dt = datetime.combine(departure_date, datetime.min.time())
    origin_dt = origin.localize(departure_dt.replace(hour=12))  # Midday for comparison
    dest_dt = origin_dt.astimezone(dest)
    
    time_diff = (dest_dt.hour - origin_dt.hour) % 24
    if time_diff > 12:
        time_diff -= 24  # Handle negative differences
    
    # Convert home times to datetime objects
    home_bedtime_dt = datetime.combine(departure_date, home_bedtime)
    home_wake_time_dt = datetime.combine(departure_date, home_wake_time)
    
    # Generate adjustment plan
    adjustment_plan = []
    days_before = 3
    
    for i in range(days_before, -1, -1):
        adjust_days_ago = departure_date - timedelta(days=i)
        
        # Calculate new times
        new_bedtime = (datetime.combine(adjust_days_ago, home_bedtime) + 
                      timedelta(hours=time_diff * (days_before - i) / days_before)).time()
        new_wake_time = (datetime.combine(adjust_days_ago, home_wake_time) + 
                        timedelta(hours=time_diff * (days_before - i) / days_before)).time()
        
        adjustment_plan.append({
            'date': adjust_days_ago,
            'bedtime': new_bedtime,
            'wake_time': new_wake_time,
            'time_diff': time_diff * (days_before - i) / days_before
        })
    
    return time_diff, adjustment_plan

def create_visualization(adjustment_plan, departure_date):
    """Create Plotly chart showing sleep and light exposure"""
    dates = []
    bedtime_hours = []
    wake_hours = []
    
    for plan in adjustment_plan:
        dates.append(plan['date'])
        bedtime_hours.append(plan['bedtime'].hour + plan['bedtime'].minute / 60.0)
        wake_hours.append(plan['wake_time'].hour + plan['wake_time'].minute / 60.0)
    
    # Create the chart
    fig = go.Figure()
    
    # Add sleep windows
    for i, plan in enumerate(adjustment_plan):
        date = plan['date']
        bedtime = plan['bedtime'].hour + plan['bedtime'].minute / 60.0
        wake_time = plan['wake_time'].hour + plan['wake_time'].minute / 60.0
        
        # Handle overnight sleep (add 24 to bedtime if it's after midnight)
        if bedtime > wake_time:
            bedtime -= 24
        
        fig.add_shape(
            type="rect",
            x0=date,
            x1=date + timedelta(days=1),
            y0=bedtime,
            y1=wake_time,
            fillcolor="blue",
            opacity=0.3,
            layer="below",
            line_width=0,
            xref="x",
            yref="y"
        )
    
    # Add recommended light exposure (morning for eastward, evening for westward)
    time_diff = adjustment_plan[-1]['time_diff'] if adjustment_plan else 0
    light_color = "yellow" if time_diff > 0 else "orange"
    
    for i, plan in enumerate(adjustment_plan):
        date = plan['date']
        if time_diff > 0:  # Eastward - morning light
            fig.add_shape(
                type="rect",
                x0=date,
                x1=date + timedelta(days=1),
                y0=6,  # 6 AM
                y1=9,  # 9 AM
                fillcolor=light_color,
                opacity=0.2,
                layer="below",
                line_width=0,
                xref="x",
                yref="y"
            )
        else:  # Westward - evening light
            fig.add_shape(
                type="rect",
                x0=date,
                x1=date + timedelta(days=1),
                y0=18,  # 6 PM
                y1=21,  # 9 PM
                fillcolor=light_color,
                opacity=0.2,
                layer="below",
                line_width=0,
                xref="x",
                yref="y"
            )
    
    fig.update_layout(
        title="Your Time Adjustment Plan",
        xaxis_title="Date",
        yaxis_title="Hour of Day",
        yaxis=dict(
            tickmode='array',
            tickvals=list(range(24)),
            ticktext=[f"{i:02d}:00" for i in range(24)]
        ),
        height=500
    )
    
    return fig

def export_plan(adjustment_plan, time_diff, origin_city, dest_city):
    """Create PDF export of the plan"""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    
    pdf.cell(200, 10, f"TimeShift Buddy - {origin_city} to {dest_city}", ln=True, align='C')
    pdf.ln(10)
    
    pdf.cell(200, 10, f"Time Difference: {time_diff:+.1f} hours", ln=True)
    pdf.ln(5)
    
    for plan in adjustment_plan:
        pdf.cell(200, 10, f"Date: {plan['date'].strftime('%Y-%m-%d')}", ln=True)
        pdf.cell(200, 10, f"  Sleep: {plan['bedtime'].strftime('%H:%M')}", ln=True)
        pdf.cell(200, 10, f"  Wake: {plan['wake_time'].strftime('%H:%M')}", ln=True)
        pdf.ln(2)
    
    return pdf

def main():
    st.title("⏰ TimeShift Buddy")
    st.subheader("Reduce jet lag with personalized adjustment plans")
    
    # User inputs
    col1, col2 = st.columns(2)
    
    with col1:
        origin_city = st.text_input("Origin City", "Kuala Lumpur")
        departure_date = st.date_input("Departure Date", datetime.now().date() + timedelta(days=7))
    
    with col2:
        dest_city = st.text_input("Destination City", "Tokyo")
        home_bedtime = st.time_input("Usual Bedtime", value=datetime.strptime("23:00", "%H:%M").time())
        home_wake_time = st.time_input("Usual Wake-up Time", value=datetime.strptime("07:00", "%H:%M").time())
    
    if st.button("Generate My Plan"):
        with st.spinner("Calculating your adjustment plan..."):
            # Get timezones
            origin_tz = get_timezone(origin_city)
            dest_tz = get_timezone(dest_city)
            
            if not origin_tz or not dest_tz:
                st.error("Could not find timezone for one of the cities. Please check the names.")
                return
            
            # Calculate adjustment
            time_diff, adjustment_plan = calculate_time_shift(
                origin_tz, dest_tz, departure_date, home_bedtime, home_wake_time
            )
            
            # Display results
            st.success(f"Time difference: {time_diff:+.1f} hours")
            
            if abs(time_diff) < 1:
                st.info("No significant time difference! Here are local routine tips:")
                st.write("- Local meal times: Breakfast 7-9 AM, Lunch 12-2 PM, Dinner 6-8 PM")
                st.write("- Business hours: Usually 9 AM - 6 PM")
                st.write("- Transportation: Metro opens around 5:30 AM")
            else:
                # Show adjustment plan
                st.subheader("Your 3-Day Adjustment Plan")
                
                for plan in adjustment_plan:
                    st.write(f"**{plan['date'].strftime('%A, %B %d')}**")
                    st.write(f"Sleep at: {plan['bedtime'].strftime('%H:%M')}")
                    st.write(f"Wake at: {plan['wake_time'].strftime('%H:%M')}")
                    st.write("---")
                
                # Show visualization
                st.subheader("Sleep & Light Exposure Timeline")
                fig = create_visualization(adjustment_plan, departure_date)
                st.plotly_chart(fig, use_container_width=True)
                
                # Light exposure tips
                if time_diff > 0:
                    st.info("💡 **Eastward Travel Tip**: Get morning sunlight to advance your clock!")
                else:
                    st.info("💡 **Westward Travel Tip**: Avoid bright evening light to delay your clock!")
                
                # Export option
                pdf = export_plan(adjustment_plan, time_diff, origin_city, dest_city)
                st.download_button(
                    label="Download Plan as PDF",
                    data=pdf.output(dest='S').encode('latin-1'),
                    file_name="timeshift_plan.pdf",
                    mime="application/pdf"
                )

if __name__ == "__main__":
    main()
EOF