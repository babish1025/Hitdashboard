from datetime import datetime
from database.models import db, CollegeLocation
from middleware.audit import log_action

def get_college_location():
    """Retrieve the official college location record."""
    loc = CollegeLocation.query.first()
    if not loc:
        loc = CollegeLocation(
            college_name="Hindusthan Institute of Technology",
            address_line="Othakkalmandapam, Pollachi Highway",
            city="Coimbatore",
            district="Coimbatore",
            state="Tamil Nadu",
            pincode="641032",
            latitude=10.9008,
            longitude=76.9942,
            official_phone="+91 422 2930 216",
            official_email="info@hit.edu.in",
            website="https://hit.edu.in",
            emergency_contact="+91 422 2611833"
        )
        db.session.add(loc)
        db.session.commit()
    return loc

def update_college_location(data):
    """
    Update official college location and contact details.
    Validates latitude (-90 to 90) and longitude (-180 to 180).
    """
    loc = get_college_location()

    try:
        lat = float(data.get('latitude', loc.latitude))
        lng = float(data.get('longitude', loc.longitude))
    except (ValueError, TypeError):
        return False, "Invalid GPS coordinates. Latitude and Longitude must be valid numbers."

    if not (-90.0 <= lat <= 90.0):
        return False, "Latitude must be between -90.0 and 90.0 degrees."
    if not (-180.0 <= lng <= 180.0):
        return False, "Longitude must be between -180.0 and 180.0 degrees."

    loc.college_name = data.get('college_name', loc.college_name).strip()
    loc.address_line = data.get('address_line', loc.address_line).strip()
    loc.city = data.get('city', loc.city).strip()
    loc.district = data.get('district', loc.district).strip()
    loc.state = data.get('state', loc.state).strip()
    loc.pincode = data.get('pincode', loc.pincode).strip()
    loc.latitude = lat
    loc.longitude = lng
    loc.official_phone = data.get('official_phone', loc.official_phone).strip()
    loc.official_email = data.get('official_email', loc.official_email).strip()
    loc.website = data.get('website', loc.website).strip()
    loc.emergency_contact = data.get('emergency_contact', loc.emergency_contact).strip()
    loc.updated_at = datetime.utcnow()

    db.session.commit()
    log_action('UPDATE_COLLEGE_LOCATION', f"Updated official college location: {loc.college_name}, Coordinates: ({lat}, {lng})")
    return True, "College location and official contact details updated successfully."
