"""
Vercel Serverless Entry Point.

This file adapts the FastAPI app for Vercel's serverless environment.
"""

from main import app

# Vercel expects the app to be named 'app' or 'handler'
# FastAPI works directly with Vercel's Python runtime
