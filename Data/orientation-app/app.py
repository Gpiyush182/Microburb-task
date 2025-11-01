# app.py
from flask import Flask, render_template, request, send_file, abort
from processing import compute_orientations

app = Flask(__name__)

@app.get("/")
def index():
    return render_template("index.html")

@app.post("/process")
def process():
    if "file" not in request.files:
        abort(400, "No file part")
    f = request.files["file"]
    if not f or f.filename == "":
        abort(400, "No file selected")

    try:
        # Compute and stream CSV back
        csv_bytes_io = compute_orientations(f.read())
        return send_file(
            csv_bytes_io,
            mimetype="text/csv",
            as_attachment=True,
            download_name="property_orientation.csv"
        )
    except Exception as e:
        # Return readable error to the UI
        abort(400, f"Processing failed: {e}")

if __name__ == "__main__":
    app.run(debug=True)
