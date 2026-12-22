import streamlit as st # type: ignore
from modules.upload_pdf.middle_layer.payment_guess import guess_payment_method
from modules.upload_pdf.reader.pdf_lines import UnreadablePdf, read_lines
from utils.css import drop_down_list
from utils.reference_data import get_payment_methods
from modules.upload_pdf.pipeline.pipeline import pipeline # type: ignore
from modules.saving_feedback import show_saving_changes
from modules.expense_checklist.entered_so_far import entered_so_far
from modules.expense_input.components.quick_reference import quick_reference

st.set_page_config(page_title="Upload Expense", page_icon="💸", layout='wide')


REVIEW_KEYS = [
    "review_expense_data",
    "edit_mode_expense",
    "data_saved_expense",
    "upload_checked_by_hand",
    "upload_pipeline_batch_key",
    "upload_pipeline_data",
    "upload_pipeline_results",
]


def clear_review():
    for key in REVIEW_KEYS:
        st.session_state.pop(key, None)


def reset_upload_expense_state():
    clear_review()
    for key in ["uploaded_pdf_files_list", "uploaded_pdf_payment_methods", "pdf_uploader"]:
        st.session_state.pop(key, None)
    st.session_state["upload_pdf_state"] = True


def _guess(file, methods):
    """Guessed payment method, worked out once per uploaded file."""
    guesses = st.session_state.setdefault("upload_payment_guesses", {})
    if file.file_id not in guesses:
        try:
            text = "\n".join(line.text for line in read_lines(file))
        except UnreadablePdf:
            text = ""  # explained on the next step
        guesses[file.file_id] = guess_payment_method(file.name, text, methods)
    return guesses[file.file_id]


def choose_payment_methods(files) -> dict:
    """One picker per file: {file id: payment method or None}."""
    drop_down_list()
    methods = get_payment_methods()
    st.markdown("### Which card is each file?")
    st.caption("Filled in when the card's name is in the file. Please check it.")
    chosen = {}
    for file in files:
        guess = _guess(file, methods)
        chosen[file.file_id] = st.selectbox(
            file.name, methods,
            index=methods.index(guess) if guess in methods else None,
            placeholder="Choose the payment method",
            key=f"payment_method_{file.file_id}",
        )
    return chosen


def upload_expense():
    st.markdown(
        "<h1 style='color: #e74c3c; text-align: center;'>Upload Your Expenses PDF Here</h1>",
        unsafe_allow_html=True,
    )

    quick_reference("upload", extra=[
        ("Statement does not match its total", "Review table",
         "Compare the rows with the PDF, fix or add rows, then tick the box."),
        ("A trip", "Review table", "Set Trip and Traveling Category on the row."),
        ("A fund pays (on upload)", "Review table", "Set the Primary Target Fund on the row."),
    ])

    # ── State init ────────────────────────────────────────────────────────
    if 'upload_pdf_state' not in st.session_state:
        st.session_state['upload_pdf_state'] = True
        st.session_state['uploaded_pdf_files_list'] = []
        st.session_state['uploaded_pdf_payment_methods'] = {}

    if st.session_state['upload_pdf_state']:
        # Shown back on the upload screen, after the save's own reruns.
        show_saving_changes("upload_expense")
        entered_so_far("upload_expense")
        uploaded_pdf = st.file_uploader(
            "Upload PDF files", type=["pdf"], accept_multiple_files=True, key="pdf_uploader",
        )
        payment_methods = choose_payment_methods(uploaded_pdf) if uploaded_pdf else {}
        missing = [file.name for file in uploaded_pdf if not payment_methods[file.file_id]]
        if missing:
            st.caption("Choose a payment method for every file to continue.")
        if st.button("Read statements", type="primary", disabled=not uploaded_pdf or bool(missing)):
            # A new upload must never reuse the previous review table.
            clear_review()
            st.session_state["uploaded_pdf_files_list"] = uploaded_pdf
            st.session_state["uploaded_pdf_payment_methods"] = payment_methods
            st.session_state["upload_pdf_state"] = False
            st.rerun()
    else:
        if st.button("← Upload other files"):
            reset_upload_expense_state()
            st.rerun()
        if pipeline(
            st.session_state["uploaded_pdf_files_list"],
            st.session_state["uploaded_pdf_payment_methods"],
        ):
            reset_upload_expense_state()
            st.rerun()


if __name__ == "__main__":
    upload_expense()
