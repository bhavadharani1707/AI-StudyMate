
import streamlit as st
from pypdf import PdfReader
from io import BytesIO

# Page configuration
st.set_page_config(
    page_title="AI StudyMate",
    page_icon="📚",
    layout="wide"
)

# Application title
st.title("📚 AI StudyMate")
st.subheader("Your AI-powered Learning Companion")

st.write(
    "Upload your study PDF and extract its content "
    "with page numbers."
)

st.divider()

# PDF upload
uploaded_file = st.file_uploader(
    "Upload your PDF document",
    type=["pdf"]
)

if uploaded_file is not None:

    st.success("PDF uploaded successfully!")

    # Read PDF
    pdf_reader = PdfReader(BytesIO(uploaded_file.getvalue()))

    total_pages = len(pdf_reader.pages)

    st.write(f"**Total Pages:** {total_pages}")

    st.divider()
    st.subheader("📄 Extracted PDF Content")

    # Extract text page by page
    for page_number, page in enumerate(pdf_reader.pages, start=1):

        text = page.extract_text() or ""

        st.markdown(f"### Page {page_number}")

        if text.strip():
            st.text_area(
                f"Extracted text - Page {page_number}",
                text,
                height=200,
                key=f"page_{page_number}"
            )
        else:
            st.warning(
                f"No extractable text found on page {page_number}."
            )

    st.success("PDF text extraction completed!")
