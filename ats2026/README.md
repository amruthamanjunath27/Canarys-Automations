# 📄 AI-Powered ATS (Applicant Tracking System)

An intelligent Applicant Tracking System built with Flask and Streamlit, featuring GPT-powered resume parsing and Azure cloud integration.

## 🚀 Features

### Core Functionality
- **AI-Powered Resume Parsing** - GPT-4 integration for accurate extraction of candidate information
- **Multi-Format Support** - PDF, DOCX, HTML, TXT, and image formats (PNG, JPG, TIFF, BMP)
- **Azure Cloud Integration** - Secure resume storage with Azure Blob Storage
- **Real-time Candidate Management** - Edit experience, company, and status information
- **Advanced Search & Filtering** - Find candidates by skills, experience, and job roles
- **HR Dashboard** - Comprehensive analytics and reporting
- **Excel Export** - Generate detailed reports for HR teams

### Technical Features
- **OCR Support** - Extract text from scanned documents and images
- **Duplicate Prevention** - Automatic detection of existing resumes
- **Multi-Interface** - Both Flask web app and Streamlit interface
- **Responsive Design** - Mobile-friendly Bootstrap UI
- **Real-time Chat** - AI-powered candidate search assistant

## 🛠️ Technology Stack

- **Backend**: Flask, Python 3.8+
- **Frontend**: HTML5, CSS3, Bootstrap 5, JavaScript
- **AI/ML**: OpenAI GPT-4, Azure OpenAI
- **Cloud**: Azure Blob Storage, Azure Form Recognizer
- **Database**: SQLite with Azure integration
- **OCR**: Tesseract, PyPDF2, pdf2image
- **UI Framework**: Streamlit (alternative interface)

## 📋 Prerequisites

- Python 3.8 or higher
- Azure account with Blob Storage
- OpenAI API key or Azure OpenAI service
- Tesseract OCR installed

## ⚙️ Installation

1. **Clone the repository**
```bash
git clone https://github.com/Darshan07082001/Ats.git
cd Ats
```

2. **Install dependencies**
```bash
pip install -r requirements.txt
```

3. **Install Tesseract OCR**
- Windows: Download from [GitHub](https://github.com/UB-Mannheim/tesseract/wiki)
- Linux: `sudo apt-get install tesseract-ocr`
- macOS: `brew install tesseract`

4. **Configure environment variables**
Create a `.env` file in the root directory:
```env
# Azure Blob Storage
AZURE_STORAGE_CONNECTION_STRING=your_connection_string
AZURE_STORAGE_CONTAINER_NAME=resumes

# OpenAI Configuration
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-4

# Azure OpenAI (Alternative)
AZURE_OPENAI_API_KEY=your_azure_openai_key
AZURE_OPENAI_API_BASE=your_azure_openai_endpoint
AZURE_OPENAI_DEPLOYMENT_NAME=your_deployment_name
AZURE_OPENAI_API_VERSION=2023-05-15

# Azure Form Recognizer (Optional)
AZURE_FORM_RECOGNIZER_ENDPOINT=your_endpoint
AZURE_FORM_RECOGNIZER_KEY=your_key
```

## 🚀 Usage

### Flask Web Application
```bash
python flask_app.py
```
Access the application at `http://localhost:5000`

### Streamlit Interface
```bash
streamlit run app.py
```
Access the application at `http://localhost:8501`

## 📱 Application Features

### 1. Resume Upload
- Drag & drop or browse to upload resumes
- Automatic parsing with GPT-4
- Real-time validation and duplicate detection
- Support for multiple file formats

### 2. Candidate Management
- View all candidates in card-based layout
- Edit candidate information (experience, company, status)
- Download resumes and export data to Excel
- Advanced filtering and search capabilities

### 3. HR Dashboard
- Weekly statistics and performance metrics
- Detailed analytics by HR personnel
- Export functionality for reports
- Real-time data visualization

### 4. AI Chat Assistant
- Natural language candidate search
- Intelligent query processing
- Contextual suggestions and recommendations

## 🔧 Configuration

### Database Setup
The application automatically initializes the SQLite database on first run. For production, consider migrating to PostgreSQL or MySQL.

### Azure Configuration
1. Create an Azure Storage Account
2. Create a container named "resumes"
3. Copy the connection string to your `.env` file

### OpenAI Setup
1. Get an API key from OpenAI or set up Azure OpenAI
2. Configure the appropriate environment variables
3. Ensure sufficient quota for GPT-4 usage

## 📊 API Endpoints

### Flask API Routes
- `POST /upload_resume` - Upload and parse resume
- `GET /api/candidates` - Fetch all candidates
- `POST /api/update_candidate` - Update candidate information
- `POST /api/search_candidates` - Search candidates
- `GET /api/weekly_stats` - Get HR statistics
- `POST /api/chat` - AI chat interface

## 🔒 Security Features

- Input validation and sanitization
- Secure file upload handling
- Environment variable configuration
- Azure cloud security integration
- Session management for multi-user access

## 🧪 Testing

Run the test suite:
```bash
python -m pytest tests/
```

## 📈 Performance Optimization

- Efficient resume parsing with fallback methods
- Optimized OCR processing for images
- Caching for frequently accessed data
- Asynchronous processing for large files

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## 📝 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🏢 About

**© 2026 GradientM IT Consulting & Services Pvt Ltd. All rights reserved.**

Developed by the GradientM team to revolutionize recruitment processes with AI-powered automation.

## 📞 Support

For support and queries:
- Email: support@gradientm.com
- GitHub Issues: [Create an issue](https://github.com/Darshan07082001/Ats/issues)

## 🔄 Version History

- **v1.0.0** - Initial release with basic ATS functionality
- **v1.1.0** - Added GPT-4 integration for resume parsing
- **v1.2.0** - Enhanced UI and added experience editing
- **v1.3.0** - Added Azure cloud integration and advanced search

---

**Built with ❤️ by GradientM IT Consulting & Services**