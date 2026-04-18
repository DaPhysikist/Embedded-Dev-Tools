#!/usr/bin/env bash
# Setup script for creating Python virtual environment and installing requirements

set -e

echo "Creating Python virtual environment..."
python3 -m venv .venv

if [ ! -f ".venv/bin/activate" ]; then
    echo "ERROR: Failed to create virtual environment"
    echo "Please ensure Python 3 is installed and available in PATH"
    exit 1
fi

echo "Activating virtual environment..."
source .venv/bin/activate

if [ ! -f "host/requirements.txt" ]; then
    echo "ERROR: host/requirements.txt not found"
    exit 1
fi

echo "Installing requirements from host/requirements.txt..."
pip install -r host/requirements.txt

echo ""
echo "Setup complete! To activate the virtual environment in future sessions:"
echo "  source .venv/bin/activate"
