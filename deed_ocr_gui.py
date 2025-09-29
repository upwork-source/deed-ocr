#!/usr/bin/env python3
"""Simple GUI for deed-ocr CLI tool.

This provides a beginner-friendly interface for the deed-ocr command-line tool.
"""

import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import (
    filedialog, messagebox, scrolledtext, ttk
)

try:
    from dotenv import load_dotenv
    DOTENV_AVAILABLE = True
except ImportError:
    DOTENV_AVAILABLE = False


class DeedOCRGUI:
    """Simple GUI for deed-ocr command-line tool."""
    
    def __init__(self, root):
        self.root = root
        self.root.title("Deed OCR - Simple Interface")
        self.root.geometry("800x1100")
        
        # Create notebook for tabs
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Create tabs
        self.create_pdf_processing_tab()
        self.create_weld_search_tab()
        self.create_stage3_tab()
        self.create_settings_tab()
        
        # Status bar
        self.status_var = tk.StringVar()
        self.status_var.set("Ready")
        status_bar = tk.Label(root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        
    def get_env_value(self, key, default=""):
        """Get environment variable value from .env file or system environment."""
        env_vars = {}
        
        # First try to load from .env file if it exists
        env_path = Path.cwd() / ".env"
        if env_path.exists():
            try:
                with open(env_path, 'r') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#') and '=' in line:
                            key_part, value_part = line.split('=', 1)
                            # Remove quotes if present
                            value_part = value_part.strip().strip('"').strip("'")
                            env_vars[key_part.strip()] = value_part
            except Exception:
                pass  # Ignore errors reading .env file
        
        # If using dotenv library, also try to load it
        if DOTENV_AVAILABLE:
            try:
                load_dotenv(env_path)
            except Exception:
                pass
        
        # Return value from .env file first, then system environment, then default
        return env_vars.get(key) or os.getenv(key, default)
        
    def create_pdf_processing_tab(self):
        """Create the PDF processing tab."""
        # PDF Processing tab
        pdf_frame = ttk.Frame(self.notebook)
        self.notebook.add(pdf_frame, text="PDF Processing")
        
        # Title
        title_label = tk.Label(pdf_frame, text="Deed PDF OCR Processing", 
                              font=("Arial", 16, "bold"))
        title_label.pack(pady=10)
        
        # Description
        desc_text = ("This tool extracts legal descriptions from deed PDFs using AI-powered OCR.\n"
                    "Select your PDF file(s) and output folder to get started.")
        desc_label = tk.Label(pdf_frame, text=desc_text, wraplength=700, justify=tk.CENTER)
        desc_label.pack(pady=5)
        
        # Input section
        input_frame = tk.LabelFrame(pdf_frame, text="Input", padx=10, pady=10)
        input_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # Input path selection
        tk.Label(input_frame, text="Select PDF file or folder:").pack(anchor=tk.W)
        input_path_frame = tk.Frame(input_frame)
        input_path_frame.pack(fill=tk.X, pady=5)
        
        self.input_path_var = tk.StringVar()
        input_entry = tk.Entry(input_path_frame, textvariable=self.input_path_var, state='readonly')
        input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        tk.Button(input_path_frame, text="Browse File", command=self.browse_input_file).pack(side=tk.RIGHT, padx=(5,0))
        tk.Button(input_path_frame, text="Browse Folder", command=self.browse_input_folder).pack(side=tk.RIGHT)
        
        # Output section
        output_frame = tk.LabelFrame(pdf_frame, text="Output", padx=10, pady=10)
        output_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # Output path selection
        tk.Label(output_frame, text="Output folder:").pack(anchor=tk.W)
        output_path_frame = tk.Frame(output_frame)
        output_path_frame.pack(fill=tk.X, pady=5)
        
        self.output_path_var = tk.StringVar()
        output_entry = tk.Entry(output_path_frame, textvariable=self.output_path_var, state='readonly')
        output_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        tk.Button(output_path_frame, text="Browse", command=self.browse_output_folder).pack(side=tk.RIGHT, padx=(5,0))
        
        # Options section
        options_frame = tk.LabelFrame(pdf_frame, text="Processing Options", padx=10, pady=10)
        options_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # OCR Engine
        engine_frame = tk.Frame(options_frame)
        engine_frame.pack(fill=tk.X, pady=2)
        tk.Label(engine_frame, text="OCR Engine:").pack(side=tk.LEFT)
        self.ocr_engine_var = tk.StringVar(value="gemini")
        engine_combo = ttk.Combobox(engine_frame, textvariable=self.ocr_engine_var, 
                                   values=["gemini", "vision-gemini"], state="readonly", width=15)
        engine_combo.pack(side=tk.LEFT, padx=(10,0))
        
        # High Accuracy Mode
        self.high_accuracy_var = tk.BooleanVar()
        tk.Checkbutton(options_frame, text="High Accuracy Mode (slower, better results)", 
                      variable=self.high_accuracy_var).pack(anchor=tk.W, pady=2)
        
        # Recursive processing
        self.recursive_var = tk.BooleanVar()
        tk.Checkbutton(options_frame, text="Process subfolders recursively", 
                      variable=self.recursive_var).pack(anchor=tk.W, pady=2)
        
        # Separate folders
        self.separate_folders_var = tk.BooleanVar()
        tk.Checkbutton(options_frame, text="Create separate output folders for each PDF", 
                      variable=self.separate_folders_var).pack(anchor=tk.W, pady=2)
        
        # Stage-2 processing
        self.stage_2_var = tk.BooleanVar()
        tk.Checkbutton(options_frame, text="Stage-2 Processing (batch mode with Excel output)", 
                      variable=self.stage_2_var).pack(anchor=tk.W, pady=2)
        
        # Process button
        process_btn = tk.Button(pdf_frame, text="Process PDFs", command=self.process_pdfs,
                               bg="#4CAF50", fg="white", font=("Arial", 12, "bold"), height=2)
        process_btn.pack(pady=20)
        
        # Progress and Output
        progress_frame = tk.LabelFrame(pdf_frame, text="Progress", padx=10, pady=10)
        progress_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        self.progress_var = tk.StringVar()
        self.progress_var.set("Ready to process")
        progress_label = tk.Label(progress_frame, textvariable=self.progress_var)
        progress_label.pack(pady=5)
        
        self.output_text = scrolledtext.ScrolledText(progress_frame, height=10, state=tk.DISABLED)
        self.output_text.pack(fill=tk.BOTH, expand=True)
        
    def create_weld_search_tab(self):
        """Create the Weld County search tab."""
        # Weld Search tab
        search_frame = ttk.Frame(self.notebook)
        self.notebook.add(search_frame, text="Weld County Search")
        
        # Create a canvas and scrollbar for scrollable content
        canvas = tk.Canvas(search_frame)
        scrollbar = ttk.Scrollbar(search_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        # Pack canvas and scrollbar
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Bind mouse wheel to canvas
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        
        # Title
        title_label = tk.Label(scrollable_frame, text="Weld County Recorder Search", 
                              font=("Arial", 16, "bold"))
        title_label.pack(pady=10)
        
        # Description
        desc_text = ("Search the Weld County Recorder's office database for records.\n"
                    "Fill in at least one search criteria below.")
        desc_label = tk.Label(scrollable_frame, text=desc_text, wraplength=700, justify=tk.CENTER)
        desc_label.pack(pady=5)
        
        # Search criteria section
        criteria_frame = tk.LabelFrame(scrollable_frame, text="Search Criteria", padx=10, pady=6)
        criteria_frame.pack(fill=tk.X, padx=20, pady=6)
        
        # Document number
        doc_frame = tk.Frame(criteria_frame)
        doc_frame.pack(fill=tk.X, pady=2)
        tk.Label(doc_frame, text="Document Number:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.doc_number_var = tk.StringVar()
        tk.Entry(doc_frame, textvariable=self.doc_number_var, width=30).pack(side=tk.LEFT, padx=(10,0))
        
        # Grantor
        grantor_frame = tk.Frame(criteria_frame)
        grantor_frame.pack(fill=tk.X, pady=2)
        tk.Label(grantor_frame, text="Grantor Name:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.grantor_var = tk.StringVar()
        tk.Entry(grantor_frame, textvariable=self.grantor_var, width=30).pack(side=tk.LEFT, padx=(10,0))
        
        # Grantee
        grantee_frame = tk.Frame(criteria_frame)
        grantee_frame.pack(fill=tk.X, pady=2)
        tk.Label(grantee_frame, text="Grantee Name:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.grantee_var = tk.StringVar()
        tk.Entry(grantee_frame, textvariable=self.grantee_var, width=30).pack(side=tk.LEFT, padx=(10,0))
        
        # Date range
        date_frame = tk.Frame(criteria_frame)
        date_frame.pack(fill=tk.X, pady=2)
        tk.Label(date_frame, text="Date Range:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        date_inner_frame = tk.Frame(date_frame)
        date_inner_frame.pack(side=tk.LEFT, padx=(10,0))
        
        tk.Label(date_inner_frame, text="Start:").pack(side=tk.LEFT)
        self.start_date_var = tk.StringVar()
        tk.Entry(date_inner_frame, textvariable=self.start_date_var, width=12).pack(side=tk.LEFT, padx=(5,10))
        
        tk.Label(date_inner_frame, text="End:").pack(side=tk.LEFT)
        self.end_date_var = tk.StringVar()
        tk.Entry(date_inner_frame, textvariable=self.end_date_var, width=12).pack(side=tk.LEFT, padx=(5,0))
        
        tk.Label(date_inner_frame, text="(MM/DD/YYYY)").pack(side=tk.LEFT, padx=(10,0))
        
        # # Document type
        doc_type_frame = tk.Frame(criteria_frame)
        doc_type_frame.pack(fill=tk.X, pady=2)
        # tk.Label(doc_type_frame, text="Document Type:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.doc_type_var = tk.StringVar()
        # doc_type_combo = ttk.Combobox(doc_type_frame, textvariable=self.doc_type_var, 
        #                              values=["", "OIL & GAS LEASE", "DEED", "MINERAL DEED", "ASSIGNMENT"], 
        #                              width=27)
        # doc_type_combo.pack(side=tk.LEFT, padx=(10,0))
        
        # PLSS section
        plss_frame = tk.LabelFrame(scrollable_frame, text="PLSS (Public Land Survey System)", padx=10, pady=6)
        plss_frame.pack(fill=tk.X, padx=20, pady=6)
        
        plss_inner_frame = tk.Frame(plss_frame)
        plss_inner_frame.pack()
        
        tk.Label(plss_inner_frame, text="Section:").pack(side=tk.LEFT)
        self.section_var = tk.StringVar()
        tk.Entry(plss_inner_frame, textvariable=self.section_var, width=10).pack(side=tk.LEFT, padx=(5,20))
        
        tk.Label(plss_inner_frame, text="Township:").pack(side=tk.LEFT)
        self.township_var = tk.StringVar()
        tk.Entry(plss_inner_frame, textvariable=self.township_var, width=10).pack(side=tk.LEFT, padx=(5,20))
        
        tk.Label(plss_inner_frame, text="Range:").pack(side=tk.LEFT)
        self.range_var = tk.StringVar()
        tk.Entry(plss_inner_frame, textvariable=self.range_var, width=10).pack(side=tk.LEFT, padx=(5,0))
        
        # Document Type Filtering section
        filter_frame = tk.LabelFrame(scrollable_frame, text="Document Type Filtering", padx=10, pady=6)
        filter_frame.pack(fill=tk.X, padx=20, pady=6)
        
        filter_inner_frame = tk.Frame(filter_frame)
        filter_inner_frame.pack(fill=tk.X)
        
        tk.Label(filter_inner_frame, text="Filter by document type:", width=20, anchor=tk.W).pack(side=tk.LEFT)
        
        self.filter_doc_types_var = tk.StringVar(value="none")
        filter_combo = ttk.Combobox(filter_inner_frame, textvariable=self.filter_doc_types_var, 
                                   values=[
                                       ("list_doc", "Legal Documents only (Deeds, Orders,Stiplulation, etc.)"),
                                       ("ogls", "Oil & Gas Leases only"),
                                       ("both", "Both Legal Docs and OGLs")
                                   ], state="readonly", width=35)
        
        # Set up the combo box with display values but store the actual values
        filter_options = [
            "Legal Documents only (Deeds, Orders, etc.)",
            "Oil & Gas Leases only", 
            "Both Legal Docs and OGLs"
        ]
        filter_values = ["list_doc", "ogls", "both"]
        
        filter_combo = ttk.Combobox(filter_inner_frame, values=filter_options, state="readonly", width=35)
        filter_combo.current(0)  # Set default to first option
        filter_combo.pack(side=tk.LEFT, padx=(10,0))
        
        # Store the combo box reference and create a mapping
        self.filter_combo = filter_combo
        self.filter_mapping = dict(zip(filter_options, filter_values))
        
        # Output file selection
        output_search_frame = tk.LabelFrame(scrollable_frame, text="Output", padx=10, pady=6)
        output_search_frame.pack(fill=tk.X, padx=20, pady=6)
        
        # JSON Output
        tk.Label(output_search_frame, text="Save JSON results to file (optional):").pack(anchor=tk.W)
        search_output_frame = tk.Frame(output_search_frame)
        search_output_frame.pack(fill=tk.X, pady=5)
        
        self.search_output_var = tk.StringVar()
        search_output_entry = tk.Entry(search_output_frame, textvariable=self.search_output_var, state='readonly')
        search_output_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        tk.Button(search_output_frame, text="Browse", command=self.browse_search_output).pack(side=tk.RIGHT, padx=(5,0))
        
        # Excel Export Option
        excel_export_frame = tk.Frame(output_search_frame)
        excel_export_frame.pack(fill=tk.X, pady=(10,0))
        
        self.export_excel_var = tk.BooleanVar()
        excel_checkbox = tk.Checkbutton(excel_export_frame, text="Export to Excel (.xlsx):", 
                                       variable=self.export_excel_var, command=self.toggle_excel_export)
        excel_checkbox.pack(side=tk.LEFT)
        
        excel_export_path_frame = tk.Frame(output_search_frame)
        excel_export_path_frame.pack(fill=tk.X, pady=5)
        
        self.excel_export_var = tk.StringVar()
        self.excel_export_entry = tk.Entry(excel_export_path_frame, textvariable=self.excel_export_var, 
                                          state='disabled')
        self.excel_export_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        self.excel_export_btn = tk.Button(excel_export_path_frame, text="Browse", 
                                         command=self.browse_excel_export, state='disabled')
        self.excel_export_btn.pack(side=tk.RIGHT, padx=(5,0))
        
        # CSV Export Option
        csv_export_frame = tk.Frame(output_search_frame)
        csv_export_frame.pack(fill=tk.X, pady=(5,0))
        
        self.export_csv_var = tk.BooleanVar()
        csv_checkbox = tk.Checkbutton(csv_export_frame, text="Export to CSV (line break-separated):", 
                                     variable=self.export_csv_var, command=self.toggle_csv_export)
        csv_checkbox.pack(side=tk.LEFT)
        
        csv_export_path_frame = tk.Frame(output_search_frame)
        csv_export_path_frame.pack(fill=tk.X, pady=5)
        
        self.csv_export_var = tk.StringVar()
        self.csv_export_entry = tk.Entry(csv_export_path_frame, textvariable=self.csv_export_var, 
                                        state='disabled')
        self.csv_export_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        self.csv_export_btn = tk.Button(csv_export_path_frame, text="Browse", 
                                       command=self.browse_csv_export, state='disabled')
        self.csv_export_btn.pack(side=tk.RIGHT, padx=(5,0))
        
        # PDF download options
        pdf_download_frame = tk.Frame(output_search_frame)
        pdf_download_frame.pack(fill=tk.X, pady=(10,0))
        
        self.download_pdfs_var = tk.BooleanVar()
        pdf_checkbox = tk.Checkbutton(pdf_download_frame, text="Download PDFs from search results:", 
                                     variable=self.download_pdfs_var, command=self.toggle_pdf_download)
        pdf_checkbox.pack(side=tk.LEFT)
        
        pdf_download_path_frame = tk.Frame(output_search_frame)
        pdf_download_path_frame.pack(fill=tk.X, pady=5)
        
        self.pdf_download_dir_var = tk.StringVar()
        self.pdf_download_entry = tk.Entry(pdf_download_path_frame, textvariable=self.pdf_download_dir_var, 
                                          state='disabled')
        self.pdf_download_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        self.pdf_download_btn = tk.Button(pdf_download_path_frame, text="Browse", 
                                         command=self.browse_pdf_download_dir, state='disabled')
        self.pdf_download_btn.pack(side=tk.RIGHT, padx=(5,0))
        
        # Search button
        search_btn = tk.Button(scrollable_frame, text="Search Records", command=self.search_weld_county,
                              bg="#2196F3", fg="white", font=("Arial", 12, "bold"), height=2)
        search_btn.pack(pady=12)
        
        # Results - give this a fixed, substantial height
        results_frame = tk.LabelFrame(scrollable_frame, text="Search Results", padx=10, pady=8)
        results_frame.pack(fill=tk.X, padx=20, pady=(8,20))
        
        self.search_results_text = scrolledtext.ScrolledText(results_frame, height=20, state=tk.DISABLED)
        self.search_results_text.pack(fill=tk.BOTH, expand=True)
    
    def create_stage3_tab(self):
        """Create the Stage 3 mineral tracking tab."""
        # Stage 3 tab
        stage3_frame = ttk.Frame(self.notebook)
        self.notebook.add(stage3_frame, text="Stage 3 - Mineral Tracking")
        
        # Title
        title_label = tk.Label(stage3_frame, text="Stage 3: Mineral Interest Ownership Tracking", 
                              font=("Arial", 16, "bold"))
        title_label.pack(pady=10)
        
        # Description
        desc_text = ("Track mineral interest ownership changes through time by analyzing\n"
                    "Weld County records and using AI to identify ownership transfers.")
        desc_label = tk.Label(stage3_frame, text=desc_text, wraplength=700, justify=tk.CENTER)
        desc_label.pack(pady=5)
        
        # Input section
        input_stage3_frame = tk.LabelFrame(stage3_frame, text="Input Data", padx=10, pady=10)
        input_stage3_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # Input file selection
        tk.Label(input_stage3_frame, text="Initial ownership data file (CSV or JSON):").pack(anchor=tk.W)
        input_stage3_path_frame = tk.Frame(input_stage3_frame)
        input_stage3_path_frame.pack(fill=tk.X, pady=5)
        
        self.stage3_input_var = tk.StringVar()
        input_stage3_entry = tk.Entry(input_stage3_path_frame, textvariable=self.stage3_input_var, state='readonly')
        input_stage3_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        tk.Button(input_stage3_path_frame, text="Browse", command=self.browse_stage3_input).pack(side=tk.RIGHT, padx=(5,0))
        
        # CSV format info
        csv_info_text = ("CSV Format: Columns should include reception_number, Township, Range, Section, aliquot\n"
                        "JSON Format: Single object or array of objects with same fields")
        csv_info_label = tk.Label(input_stage3_frame, text=csv_info_text, font=("Arial", 9), fg="gray")
        csv_info_label.pack(anchor=tk.W, pady=(2,0))
        
        # Output section
        output_stage3_frame = tk.LabelFrame(stage3_frame, text="Output", padx=10, pady=10)
        output_stage3_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # Output directory selection
        tk.Label(output_stage3_frame, text="Results output directory:").pack(anchor=tk.W)
        output_stage3_path_frame = tk.Frame(output_stage3_frame)
        output_stage3_path_frame.pack(fill=tk.X, pady=5)
        
        self.stage3_output_var = tk.StringVar()
        output_stage3_entry = tk.Entry(output_stage3_path_frame, textvariable=self.stage3_output_var, state='readonly')
        output_stage3_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        tk.Button(output_stage3_path_frame, text="Browse", command=self.browse_stage3_output).pack(side=tk.RIGHT, padx=(5,0))
        
        # CSV export option
        csv_export_frame = tk.Frame(output_stage3_frame)
        csv_export_frame.pack(fill=tk.X, pady=(10,0))
        
        self.stage3_export_csv_var = tk.BooleanVar()
        csv_checkbox = tk.Checkbutton(csv_export_frame, text="Export final ownership to CSV:", 
                                     variable=self.stage3_export_csv_var, command=self.toggle_csv_export)
        csv_checkbox.pack(side=tk.LEFT)
        
        csv_export_path_frame = tk.Frame(output_stage3_frame)
        csv_export_path_frame.pack(fill=tk.X, pady=5)
        
        self.stage3_csv_export_var = tk.StringVar()
        self.csv_export_entry = tk.Entry(csv_export_path_frame, textvariable=self.stage3_csv_export_var, 
                                        state='disabled')
        self.csv_export_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        self.csv_export_btn = tk.Button(csv_export_path_frame, text="Browse", 
                                       command=self.browse_stage3_csv_export, state='disabled')
        self.csv_export_btn.pack(side=tk.RIGHT, padx=(5,0))
        
        # Process button
        process_stage3_btn = tk.Button(stage3_frame, text="Start Mineral Tracking", 
                                      command=self.process_stage3,
                                      bg="#9C27B0", fg="white", font=("Arial", 12, "bold"), height=2)
        process_stage3_btn.pack(pady=20)
        
        # Progress and Output
        progress_stage3_frame = tk.LabelFrame(stage3_frame, text="Progress & Results", padx=10, pady=10)
        progress_stage3_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        self.stage3_progress_var = tk.StringVar()
        self.stage3_progress_var.set("Ready to track mineral interests")
        progress_stage3_label = tk.Label(progress_stage3_frame, textvariable=self.stage3_progress_var)
        progress_stage3_label.pack(pady=5)
        
        self.stage3_output_text = scrolledtext.ScrolledText(progress_stage3_frame, height=12, state=tk.DISABLED)
        self.stage3_output_text.pack(fill=tk.BOTH, expand=True)
        
    def create_settings_tab(self):
        """Create the settings tab."""
        # Settings tab
        settings_frame = ttk.Frame(self.notebook)
        self.notebook.add(settings_frame, text="Settings")
        
        # Title
        title_label = tk.Label(settings_frame, text="Environment Settings", 
                              font=("Arial", 16, "bold"))
        title_label.pack(pady=10)
        
        # API Keys section
        api_frame = tk.LabelFrame(settings_frame, text="API Keys", padx=10, pady=10)
        api_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # Google AI API Key
        google_frame = tk.Frame(api_frame)
        google_frame.pack(fill=tk.X, pady=5)
        tk.Label(google_frame, text="Google AI API Key:", width=20, anchor=tk.W).pack(side=tk.LEFT)
        self.google_api_var = tk.StringVar(value=self.get_env_value("GOOGLE_AI_API_KEY"))
        google_entry = tk.Entry(google_frame, textvariable=self.google_api_var, show="*", width=40)
        google_entry.pack(side=tk.LEFT, padx=(10,0))
        
        # Weld County Session ID
        weld_frame = tk.Frame(api_frame)
        weld_frame.pack(fill=tk.X, pady=5)
        tk.Label(weld_frame, text="Weld County Session ID:", width=20, anchor=tk.W).pack(side=tk.LEFT)
        self.weld_session_var = tk.StringVar(value=self.get_env_value("WELD_JSESSIONID"))
        weld_entry = tk.Entry(weld_frame, textvariable=self.weld_session_var, width=40)
        weld_entry.pack(side=tk.LEFT, padx=(10,0))
        
        # File paths section
        paths_frame = tk.LabelFrame(settings_frame, text="TRS Validation Files (Optional)", padx=10, pady=10)
        paths_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # TRS Complete
        trs_complete_frame = tk.Frame(paths_frame)
        trs_complete_frame.pack(fill=tk.X, pady=2)
        tk.Label(trs_complete_frame, text="TRS Complete:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.trs_complete_var = tk.StringVar(value=self.get_env_value("TRS_CODE_COMPLETE"))
        tk.Entry(trs_complete_frame, textvariable=self.trs_complete_var, state='readonly').pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10,5))
        tk.Button(trs_complete_frame, text="Browse", command=self.browse_trs_complete).pack(side=tk.RIGHT)
        
        # TRS Without
        trs_without_frame = tk.Frame(paths_frame)
        trs_without_frame.pack(fill=tk.X, pady=2)
        tk.Label(trs_without_frame, text="TRS Without:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.trs_without_var = tk.StringVar(value=self.get_env_value("TRS_CODE_WITHOUT"))
        tk.Entry(trs_without_frame, textvariable=self.trs_without_var, state='readonly').pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10,5))
        tk.Button(trs_without_frame, text="Browse", command=self.browse_trs_without).pack(side=tk.RIGHT)
        
        # Counties JSON
        counties_frame = tk.Frame(paths_frame)
        counties_frame.pack(fill=tk.X, pady=2)
        tk.Label(counties_frame, text="Counties JSON:", width=15, anchor=tk.W).pack(side=tk.LEFT)
        self.counties_var = tk.StringVar(value=self.get_env_value("COUNTIES_JSON_PATH"))
        tk.Entry(counties_frame, textvariable=self.counties_var, state='readonly').pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10,5))
        tk.Button(counties_frame, text="Browse", command=self.browse_counties).pack(side=tk.RIGHT)
        
        # Buttons frame
        buttons_frame = tk.Frame(settings_frame)
        buttons_frame.pack(pady=20)
        
        # Reload settings button
        reload_btn = tk.Button(buttons_frame, text="Reload from Environment", command=self.reload_settings,
                              bg="#4CAF50", fg="white", font=("Arial", 10, "bold"))
        reload_btn.pack(side=tk.LEFT, padx=(0,10))
        
        # Save settings button
        save_btn = tk.Button(buttons_frame, text="Save Settings", command=self.save_settings,
                            bg="#FF9800", fg="white", font=("Arial", 12, "bold"), height=2)
        save_btn.pack(side=tk.LEFT)
        
        # Instructions
        instructions_frame = tk.LabelFrame(settings_frame, text="Instructions", padx=10, pady=10)
        instructions_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        instructions_text = """Getting Started:

1. GOOGLE AI API KEY: Required for PDF processing and Stage 3 tracking
   - Get it from: https://aistudio.google.com/prompts/new_chat
   - Click "Create API Key" and copy the key

2. WELD COUNTY SESSION ID: Required for Weld County searches and Stage 3 tracking
   - Visit: https://www.weldgov.com/departments/recording/
   - Open browser developer tools (F12)
   - Look for JSESSIONID in cookies or network requests
   
3. TRS Validation Files: Optional, improves location accuracy
   - These are JSON files with TRS (Township, Range, Section) validation data
   - Contact your administrator for these files

Auto-Loading Settings:
- Settings are automatically loaded from .env file (if exists) or system environment
- .env file should be in the project root directory
- Environment variables take precedence over .env file values
- Leave fields empty if no values are found

Features:
- PDF Processing: Extract legal descriptions from deed PDFs
- Weld County Search: Search recorder's database for records
  * NEW: Can now download PDFs directly from search results
  * NEW: Export search results to Excel (.xlsx) or CSV format
  * Excel format matches "weld county search.csv" template structure
  * Check "Download PDFs from search results" and select a download directory
- Stage 3 Tracking: Track mineral interest ownership changes through time
- Stage-2 Processing: Batch operations on folders

Tips:
- Start with a single PDF file to test the system
- Use High Accuracy Mode for better results (slower)
- Stage 3 requires both API keys and can take significant time for complex ownership chains
- PDF downloads from Weld County search are saved using instrument numbers as filenames
- Large searches with PDF downloads may take considerable time
- Excel export format: Grantors = grantors (semicolon-separated), Rec. No = instrument_number, etc.
- CSV export uses semicolon separators to match the template format"""
        
        # Use ScrolledText instead of Label for scrollable instructions
        instructions_text_widget = scrolledtext.ScrolledText(instructions_frame, height=15, 
                                                            wrap=tk.WORD, state=tk.DISABLED)
        instructions_text_widget.pack(fill=tk.BOTH, expand=True)
        
        # Insert the instructions text
        instructions_text_widget.config(state=tk.NORMAL)
        instructions_text_widget.insert(tk.END, instructions_text)
        instructions_text_widget.config(state=tk.DISABLED)
        
    def browse_input_file(self):
        """Browse for input PDF file."""
        filename = filedialog.askopenfilename(
            title="Select PDF file",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")]
        )
        if filename:
            self.input_path_var.set(filename)
            
    def browse_input_folder(self):
        """Browse for input folder."""
        foldername = filedialog.askdirectory(title="Select folder containing PDF files")
        if foldername:
            self.input_path_var.set(foldername)
            
    def browse_output_folder(self):
        """Browse for output folder."""
        foldername = filedialog.askdirectory(title="Select output folder")
        if foldername:
            self.output_path_var.set(foldername)
            
    def browse_search_output(self):
        """Browse for search results output file."""
        filename = filedialog.asksaveasfilename(
            title="Save search results as",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if filename:
            self.search_output_var.set(filename)
            
    def toggle_pdf_download(self):
        """Toggle PDF download fields based on checkbox state."""
        if self.download_pdfs_var.get():
            self.pdf_download_entry.config(state='normal')
            self.pdf_download_btn.config(state='normal')
        else:
            self.pdf_download_entry.config(state='disabled')
            self.pdf_download_btn.config(state='disabled')
            self.pdf_download_dir_var.set("")
            
    def browse_pdf_download_dir(self):
        """Browse for PDF download directory."""
        foldername = filedialog.askdirectory(title="Select directory to download PDFs")
        if foldername:
            self.pdf_download_dir_var.set(foldername)
            
    def toggle_excel_export(self):
        """Toggle Excel export fields based on checkbox state."""
        if self.export_excel_var.get():
            self.excel_export_entry.config(state='normal')
            self.excel_export_btn.config(state='normal')
        else:
            self.excel_export_entry.config(state='disabled')
            self.excel_export_btn.config(state='disabled')
            self.excel_export_var.set("")
            
    def browse_excel_export(self):
        """Browse for Excel export file."""
        filename = filedialog.asksaveasfilename(
            title="Save Excel export as",
            defaultextension=".xlsx",
            filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")]
        )
        if filename:
            self.excel_export_var.set(filename)
            
    def toggle_csv_export(self):
        """Toggle CSV export fields based on checkbox state."""
        if self.export_csv_var.get():
            self.csv_export_entry.config(state='normal')
            self.csv_export_btn.config(state='normal')
        else:
            self.csv_export_entry.config(state='disabled')
            self.csv_export_btn.config(state='disabled')
            self.csv_export_var.set("")
            
    def browse_csv_export(self):
        """Browse for CSV export file."""
        filename = filedialog.asksaveasfilename(
            title="Save CSV export as",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if filename:
            self.csv_export_var.set(filename)
            
    def browse_trs_complete(self):
        """Browse for TRS complete file."""
        filename = filedialog.askopenfilename(
            title="Select TRS Complete JSON file",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if filename:
            self.trs_complete_var.set(filename)
            
    def browse_trs_without(self):
        """Browse for TRS without file."""
        filename = filedialog.askopenfilename(
            title="Select TRS Without JSON file",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if filename:
            self.trs_without_var.set(filename)
            
    def browse_counties(self):
        """Browse for counties JSON file."""
        filename = filedialog.askopenfilename(
            title="Select Counties JSON file",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if filename:
            self.counties_var.set(filename)
            
    def reload_settings(self):
        """Reload settings from environment variables and .env file."""
        try:
            self.google_api_var.set(self.get_env_value("GOOGLE_AI_API_KEY"))
            self.weld_session_var.set(self.get_env_value("WELD_JSESSIONID"))
            self.trs_complete_var.set(self.get_env_value("TRS_CODE_COMPLETE"))
            self.trs_without_var.set(self.get_env_value("TRS_CODE_WITHOUT"))
            self.counties_var.set(self.get_env_value("COUNTIES_JSON_PATH"))
            
            messagebox.showinfo("Success", "Settings reloaded from environment and .env file!")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to reload settings: {str(e)}")
    
    def save_settings(self):
        """Save environment settings."""
        try:
            # Create or update .env file
            env_path = Path.cwd() / ".env"
            env_vars = {}
            
            # Read existing .env if it exists
            if env_path.exists():
                with open(env_path, 'r') as f:
                    for line in f:
                        if '=' in line and not line.strip().startswith('#'):
                            key, value = line.strip().split('=', 1)
                            env_vars[key] = value
                            
            # Update with GUI values
            if self.google_api_var.get().strip():
                env_vars["GOOGLE_AI_API_KEY"] = self.google_api_var.get().strip()
            if self.weld_session_var.get().strip():
                env_vars["WELD_JSESSIONID"] = self.weld_session_var.get().strip()
            if self.trs_complete_var.get().strip():
                env_vars["TRS_CODE_COMPLETE"] = self.trs_complete_var.get().strip()
            if self.trs_without_var.get().strip():
                env_vars["TRS_CODE_WITHOUT"] = self.trs_without_var.get().strip()
            if self.counties_var.get().strip():
                env_vars["COUNTIES_JSON_PATH"] = self.counties_var.get().strip()
                
            # Write .env file
            with open(env_path, 'w') as f:
                for key, value in env_vars.items():
                    f.write(f"{key}={value}\n")
                    
            messagebox.showinfo("Success", "Settings saved to .env file!")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save settings: {str(e)}")
            
    def log_output(self, text):
        """Add text to the output log."""
        self.output_text.config(state=tk.NORMAL)
        self.output_text.insert(tk.END, text + "\n")
        self.output_text.see(tk.END)
        self.output_text.config(state=tk.DISABLED)
        self.root.update()
        
    def log_search_results(self, text):
        """Add text to the search results log."""
        self.search_results_text.config(state=tk.NORMAL)
        self.search_results_text.insert(tk.END, text + "\n")
        self.search_results_text.see(tk.END)
        self.search_results_text.config(state=tk.DISABLED)
        self.root.update()
        
    def clear_output(self):
        """Clear the output log."""
        self.output_text.config(state=tk.NORMAL)
        self.output_text.delete(1.0, tk.END)
        self.output_text.config(state=tk.DISABLED)
        
    def clear_search_results(self):
        """Clear the search results log."""
        self.search_results_text.config(state=tk.NORMAL)
        self.search_results_text.delete(1.0, tk.END)
        self.search_results_text.config(state=tk.DISABLED)
        
    def run_command_in_thread(self, cmd, callback=None):
        """Run a command in a separate thread to avoid blocking the GUI."""
        def run():
            try:
                # Start the process
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    universal_newlines=True
                )
                
                # Read output line by line
                for line in iter(process.stdout.readline, ''):
                    if line:
                        if callback:
                            callback(line.rstrip())
                        else:
                            self.log_output(line.rstrip())
                
                # Wait for process to complete
                process.wait()
                
                if process.returncode == 0:
                    if callback:
                        callback("✅ Command completed successfully!")
                    else:
                        self.log_output("✅ Command completed successfully!")
                    self.status_var.set("Ready")
                else:
                    if callback:
                        callback(f"❌ Command failed with exit code {process.returncode}")
                    else:
                        self.log_output(f"❌ Command failed with exit code {process.returncode}")
                    self.status_var.set("Error")
                    
            except Exception as e:
                if callback:
                    callback(f"❌ Error running command: {str(e)}")
                else:
                    self.log_output(f"❌ Error running command: {str(e)}")
                self.status_var.set("Error")
                
        thread = threading.Thread(target=run)
        thread.daemon = True
        thread.start()
        
    def process_pdfs(self):
        """Process PDFs using the deed-ocr CLI."""
        input_path = self.input_path_var.get().strip()
        output_path = self.output_path_var.get().strip()
        
        if not input_path:
            messagebox.showerror("Error", "Please select an input PDF file or folder.")
            return
            
        if not output_path:
            messagebox.showerror("Error", "Please select an output folder.")
            return
            
        if not os.path.exists(input_path):
            messagebox.showerror("Error", "Input path does not exist.")
            return
            
        # Clear previous output
        self.clear_output()
        
        # Build command
        cmd = [sys.executable, "-m", "deed_ocr.cli", "process"]
        cmd.extend(["--input", input_path])
        cmd.extend(["--output", output_path])
        cmd.extend(["--ocr-engine", self.ocr_engine_var.get()])
        cmd.append("--verbose")
        
        if self.high_accuracy_var.get():
            cmd.append("--high-accuracy")
            
        if self.recursive_var.get():
            cmd.append("--recursive")
            
        if self.separate_folders_var.get():
            cmd.append("--separate-folders")
            
        if self.stage_2_var.get():
            cmd.append("--stage-2")
            
        # Add API key if provided
        api_key = self.google_api_var.get().strip()
        if api_key:
            cmd.extend(["--api-key", api_key])
            
        # Add TRS validation files if provided
        if self.trs_complete_var.get().strip():
            cmd.extend(["--trs-code-complete-path", self.trs_complete_var.get().strip()])
        if self.trs_without_var.get().strip():
            cmd.extend(["--trs-code-without-path", self.trs_without_var.get().strip()])
        if self.counties_var.get().strip():
            cmd.extend(["--counties-json-path", self.counties_var.get().strip()])
            
        self.status_var.set("Processing PDFs...")
        self.log_output(f"🚀 Starting PDF processing...")
        self.log_output(f"Command: {' '.join(cmd)}")
        self.log_output("=" * 50)
        
        # Run command in thread
        self.run_command_in_thread(cmd)
        
    def search_weld_county(self):
        """Search Weld County records."""
        # Check if any search criteria is provided
        criteria = [
            self.doc_number_var.get().strip(),
            self.grantor_var.get().strip(),
            self.grantee_var.get().strip(),
            self.start_date_var.get().strip(),
            self.end_date_var.get().strip(),
            self.doc_type_var.get().strip(),
            self.section_var.get().strip(),
            self.township_var.get().strip(),
            self.range_var.get().strip()
        ]
        
        if not any(criteria):
            messagebox.showerror("Error", "Please provide at least one search criteria.")
            return
            
        # Clear previous results
        self.clear_search_results()
        
        # Build command
        cmd = [sys.executable, "-m", "deed_ocr.cli", "weld-search"]
        cmd.append("--verbose")
        
        if self.doc_number_var.get().strip():
            cmd.extend(["--document-number", self.doc_number_var.get().strip()])
        if self.grantor_var.get().strip():
            cmd.extend(["--grantor", self.grantor_var.get().strip()])
        if self.grantee_var.get().strip():
            cmd.extend(["--grantee", self.grantee_var.get().strip()])
        if self.start_date_var.get().strip():
            cmd.extend(["--start-date", self.start_date_var.get().strip()])
        if self.end_date_var.get().strip():
            cmd.extend(["--end-date", self.end_date_var.get().strip()])
        if self.doc_type_var.get().strip():
            cmd.extend(["--document-type", self.doc_type_var.get().strip()])
        if self.section_var.get().strip():
            cmd.extend(["--section", self.section_var.get().strip()])
        if self.township_var.get().strip():
            cmd.extend(["--township", self.township_var.get().strip()])
        if self.range_var.get().strip():
            cmd.extend(["--range", self.range_var.get().strip()])
        if self.search_output_var.get().strip():
            cmd.extend(["--output", self.search_output_var.get().strip()])
            
        # Add PDF download options
        if self.download_pdfs_var.get() and self.pdf_download_dir_var.get().strip():
            cmd.extend(["--download-pdfs", self.pdf_download_dir_var.get().strip()])
            
        # Add Excel export if requested
        if self.export_excel_var.get() and self.excel_export_var.get().strip():
            cmd.extend(["--excel-output", self.excel_export_var.get().strip()])
            
        # Add CSV export if requested
        if self.export_csv_var.get() and self.csv_export_var.get().strip():
            cmd.extend(["--csv-output", self.csv_export_var.get().strip()])
            
        # Add session ID if provided
        session_id = self.weld_session_var.get().strip()
        if session_id:
            cmd.extend(["--jsessionid", session_id])
        
        # Add document type filtering
        filter_display_value = self.filter_combo.get()
        filter_option = self.filter_mapping.get(filter_display_value, "none")
        if filter_option != "none":
            cmd.extend(["--filter-doc-types", filter_option])
            
        self.status_var.set("Searching Weld County records...")
        self.log_search_results(f"🔍 Starting Weld County search...")
        if filter_option != "none":
            self.log_search_results(f"📋 Document type filtering: {filter_option}")
        self.log_search_results(f"Command: {' '.join(cmd)}")
        self.log_search_results("=" * 50)
        
        # Run command in thread
        self.run_command_in_thread(cmd, callback=self.log_search_results)
    
    def browse_stage3_input(self):
        """Browse for Stage 3 input file (CSV or JSON)."""
        filename = filedialog.askopenfilename(
            title="Select initial ownership data file",
            filetypes=[("CSV files", "*.csv"), ("JSON files", "*.json"), ("All files", "*.*")]
        )
        if filename:
            self.stage3_input_var.set(filename)
            
    def browse_stage3_output(self):
        """Browse for Stage 3 output directory."""
        foldername = filedialog.askdirectory(title="Select output directory for Stage 3 results")
        if foldername:
            self.stage3_output_var.set(foldername)
            
    def toggle_csv_export(self):
        """Toggle CSV export fields based on checkbox state."""
        if self.stage3_export_csv_var.get():
            self.csv_export_entry.config(state='normal')
            self.csv_export_btn.config(state='normal')
        else:
            self.csv_export_entry.config(state='disabled')
            self.csv_export_btn.config(state='disabled')
            self.stage3_csv_export_var.set("")
            
    def browse_stage3_csv_export(self):
        """Browse for Stage 3 CSV export file."""
        filename = filedialog.asksaveasfilename(
            title="Save final ownership CSV as",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if filename:
            self.stage3_csv_export_var.set(filename)
            
    def log_stage3_output(self, text):
        """Add text to the Stage 3 output log."""
        self.stage3_output_text.config(state=tk.NORMAL)
        self.stage3_output_text.insert(tk.END, text + "\n")
        self.stage3_output_text.see(tk.END)
        self.stage3_output_text.config(state=tk.DISABLED)
        self.root.update()
        
    def clear_stage3_output(self):
        """Clear the Stage 3 output log."""
        self.stage3_output_text.config(state=tk.NORMAL)
        self.stage3_output_text.delete(1.0, tk.END)
        self.stage3_output_text.config(state=tk.DISABLED)
        
    def process_stage3(self):
        """Process Stage 3 mineral tracking."""
        input_path = self.stage3_input_var.get().strip()
        output_path = self.stage3_output_var.get().strip()
        
        if not input_path:
            messagebox.showerror("Error", "Please select an input data file (CSV or JSON).")
            return
            
        if not output_path:
            messagebox.showerror("Error", "Please select an output directory.")
            return
            
        if not os.path.exists(input_path):
            messagebox.showerror("Error", "Input file does not exist.")
            return
            
        # Check for required environment variables
        api_key = self.google_api_var.get().strip() or self.get_env_value("GOOGLE_AI_API_KEY")
        session_id = self.weld_session_var.get().strip() or self.get_env_value("WELD_JSESSIONID")
        
        if not api_key:
            messagebox.showerror("Error", "Google AI API Key is required. Please set it in the Settings tab.")
            return
            
        if not session_id:
            messagebox.showerror("Error", "Weld County Session ID is required. Please set it in the Settings tab.")
            return
            
        # Clear previous output
        self.clear_stage3_output()
        
        # Build command
        cmd = [sys.executable, "stage_3_mineral_tracking.py"]
        cmd.append(input_path)
        cmd.extend(["--output-dir", output_path])
        
        # Add CSV export if requested
        if self.stage3_export_csv_var.get() and self.stage3_csv_export_var.get().strip():
            cmd.extend(["--export-csv", self.stage3_csv_export_var.get().strip()])
            
        # Add API credentials
        if api_key:
            cmd.extend(["--api-key", api_key])
        if session_id:
            cmd.extend(["--jsessionid", session_id])
            
        self.status_var.set("Running Stage 3 mineral tracking...")
        self.stage3_progress_var.set("Starting mineral interest tracking...")
        self.log_stage3_output(f"🚀 Starting Stage 3 mineral interest tracking...")
        self.log_stage3_output(f"Input file: {input_path}")
        self.log_stage3_output(f"Output directory: {output_path}")
        if self.stage3_export_csv_var.get() and self.stage3_csv_export_var.get().strip():
            self.log_stage3_output(f"CSV export: {self.stage3_csv_export_var.get().strip()}")
        self.log_stage3_output("=" * 60)
        
        # Run command in thread with Stage 3 specific callback
        def stage3_callback(text):
            self.log_stage3_output(text)
            # Update progress based on key messages
            if "PROCESSING GRANTOR" in text:
                self.stage3_progress_var.set("Processing grantor...")
            elif "GENERATION" in text:
                self.stage3_progress_var.set("Processing generation...")
            elif "Downloading" in text:
                self.stage3_progress_var.set("Downloading PDF...")
            elif "Analyzing with AI" in text:
                self.stage3_progress_var.set("Analyzing with AI...")
            elif "COMPLETED" in text:
                self.stage3_progress_var.set("Tracking completed!")
            elif "Command completed successfully" in text:
                self.stage3_progress_var.set("All processing completed successfully!")
            elif "Command failed" in text or "Error" in text:
                self.stage3_progress_var.set("Error occurred during processing")
        
        self.run_command_in_thread(cmd, callback=stage3_callback)


def main():
    """Main function to run the GUI."""
    root = tk.Tk()
    app = DeedOCRGUI(root)
    
    # Center the window
    root.update_idletasks()
    x = (root.winfo_screenwidth() // 2) - (root.winfo_width() // 2)
    y = (root.winfo_screenheight() // 2) - (root.winfo_height() // 2)
    root.geometry(f"+{x}+{y}")
    
    root.mainloop()


if __name__ == "__main__":
    main() 