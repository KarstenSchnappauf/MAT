#!/bin/bash
# EU Laws Scraper Environment Setup

echo "🔧 Setting up EU Laws Scraper environment..."

# Create virtual environment
python -m venv eu_scraper_env

# Activate environment
source eu_scraper_env/bin/activate

# Upgrade pip
pip install --upgrade pip

# Install requirements
pip install -r requirements.txt

echo "✅ Environment setup complete!"
echo "📝 To activate: source eu_scraper_env/bin/activate"
echo "🚀 To run: python eu_scrapper.py"