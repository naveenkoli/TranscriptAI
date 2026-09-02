"""
Professional HTML Email Template Builder for Blue Chip Informatics.

Premium branded, table-based HTML emails with inline CSS.
Compatible with Outlook, Gmail, and Apple Mail.
"""

import base64
from pathlib import Path
from datetime import datetime


_STATIC_DIR = Path(__file__).parent / "static" / "images"

# BCI brand palette
_C1 = "#0a1628"   # deep dark navy
_C2 = "#0d2b6e"   # rich navy
_C3 = "#1565c0"   # medium blue
_C4 = "#0288d1"   # accent blue

_BCI_PHONE   = "+91 7899774088"
_BCI_EMAIL   = "mktg@bcinformatics.com"
_BCI_WEBSITE = "www.bcinformatics.com"


def _load_image_base64(filename: str) -> str:
    filepath = _STATIC_DIR / filename
    if not filepath.exists():
        return ""
    with open(filepath, "rb") as f:
        data = base64.b64encode(f.read()).decode("utf-8")
    ext = filepath.suffix.lstrip(".").lower()
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}.get(ext, "image/png")
    return f"data:{mime};base64,{data}"


def _get_logo_uri() -> str:
    return _load_image_base64("bci_logo_small.png") or _load_image_base64("bci_logo.png")


def _get_banner_uri() -> str:
    # Prefer high-quality PNG, fall back to JPEG
    return _load_image_base64("email_banner.png") or _load_image_base64("email_banner.jpg")


def build_html_email(
    body_text: str,
    recipient_name: str = "",
    customer_company: str = "",
    caller_name: str = "",
    is_followup: bool = True,
    cta_text: str = "",
    cta_url: str = "mailto:mktg@bcinformatics.com",
) -> str:
    """
    Wrap LLM-generated email body in a premium branded HTML template.
    Returns a complete, self-contained HTML email string.
    """
    logo_uri   = _get_logo_uri()
    banner_uri = _get_banner_uri()
    year       = datetime.now().year

    if not cta_text:
        cta_text = "Schedule a Consultation" if is_followup else "Get in Touch"

    body_html        = _text_to_html(body_text)
    sig_name         = caller_name or "Sales Team"
    sig_initial      = sig_name[0].upper()
    email_type_short = "FOLLOW-UP" if is_followup else "THANK YOU"
    prepared_for     = customer_company or recipient_name or ""

    # ── Pre-compute conditional blocks ───────────────────────────────────────

    if logo_uri:
        logo_tag = (
            f'<img src="{logo_uri}" alt="Blue Chip Informatics" width="155" '
            f'style="display:block; height:auto; border:0; max-width:155px;">'
        )
    else:
        logo_tag = (
            '<span style="font-size:17px; font-weight:700; color:#ffffff; '
            "font-family:'Segoe UI',sans-serif;\"></span>"
        )

    # When the banner image is present it IS the header — no gradient bar above it.
    # When no banner is available, fall back to a compact gradient header with the logo.
    if banner_uri:
        header_section = (
            f'<tr><td style="padding:0; line-height:0; font-size:0;">'
            f'<img src="{banner_uri}" alt="Blue Chip Informatics — ERP Consultant" '
            f'width="620" style="display:block; width:100%; max-width:620px; '
            f'height:auto; border:0;" /></td></tr>'
        )
    else:
        header_section = (
            f'<tr><td bgcolor="{_C2}" '
            f'style="background-color:{_C2}; '
            f'background:linear-gradient(135deg,{_C1} 0%,{_C2} 45%,{_C3} 80%,{_C4} 100%); '
            f'padding:22px 32px 20px 32px;">'
            + logo_tag
            + '</td></tr>'
        )

    if caller_name:
        title_row = (
            '<p style="margin:0 0 1px 0; font-size:12px; color:#64748b; '
            "font-family:'Segoe UI',sans-serif;\">Sales Representative</p>"
        )
    else:
        title_row = ""

    # ── HTML template ────────────────────────────────────────────────────────

    html = f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="X-UA-Compatible" content="IE=edge">
  <meta name="format-detection" content="telephone=no,date=no,address=no,email=no">
  <title>Blue Chip Informatics — Professional Correspondence</title>
  <!--[if mso]>
  <noscript><xml><o:OfficeDocumentSettings><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings></xml></noscript>
  <![endif]-->
</head>
<body style="margin:0; padding:0; background-color:#e8edf5; -webkit-font-smoothing:antialiased; mso-line-height-rule:exactly;">

<!-- Hidden preheader text (shows in email client inbox preview) -->
<div style="display:none; max-height:0; overflow:hidden; font-size:1px; line-height:1px; color:#e8edf5; opacity:0;">
  Professional correspondence from Blue Chip Informatics Pvt. Ltd. &mdash; ERP Consulting&zwnj;&nbsp;
</div>

<!-- OUTER WRAPPER -->
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#e8edf5;">
  <tr>
    <td align="center" style="padding:32px 12px 48px 12px;">

      <!-- EMAIL CARD (620px) -->
      <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="620"
             style="max-width:620px; width:100%; background-color:#ffffff; border-radius:16px;
                    overflow:hidden; box-shadow:0 8px 48px rgba(10,22,40,0.14);">

        <!-- TOP ACCENT STRIPE -->
        <tr>
          <td height="5" bgcolor="{_C4}"
              style="background-color:{_C4}; background:linear-gradient(90deg,{_C4} 0%,{_C3} 50%,{_C2} 100%);
                     height:5px; font-size:0; line-height:0; mso-line-height-rule:exactly;">&nbsp;</td>
        </tr>

        <!-- HEADER / BANNER (banner replaces gradient bar when image is available) -->
        {header_section}

        <!-- EMAIL TYPE BADGE -->
        <tr>
          <td style="padding:28px 36px 4px 36px; background:#ffffff;">
            <table role="presentation" cellspacing="0" cellpadding="0" border="0">
              <tr>
                <td style="border-left:4px solid {_C3}; padding-left:14px;">
                  <span style="display:block; font-size:10px; font-weight:700; color:{_C3};
                               text-transform:uppercase; letter-spacing:2.5px;
                               font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;">{email_type_short}</span>
                  <span style="display:block; font-size:11px; color:#94a3b8; margin-top:3px;
                               font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;">
                    Blue Chip Informatics Pvt. Ltd.{"&ensp;&bull;&ensp;" + _escape(prepared_for) if prepared_for else ""}
                  </span>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- EMAIL BODY -->
        <tr>
          <td style="padding:18px 36px 12px 36px; background:#ffffff;">{body_html}</td>
        </tr>

        <!-- CTA BUTTON -->
        <tr>
          <td align="center" bgcolor="#ffffff" style="padding:8px 36px 32px 36px; background-color:#ffffff;">
            <!--[if mso]>
            <table role="presentation" cellspacing="0" cellpadding="0" border="0" align="center">
              <tr>
                <td align="center" bgcolor="{_C3}"
                    style="background-color:{_C3}; border-radius:30px; mso-padding-alt:0;">
                  <a href="{cta_url}"
                     style="display:inline-block; padding:15px 46px; font-size:14px; font-weight:700;
                            color:#ffffff; text-decoration:none; letter-spacing:0.6px; border-radius:30px;
                            font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;
                            mso-padding-alt:15px 46px;">{cta_text}</a>
                </td>
              </tr>
            </table>
            <![endif]-->
            <!--[if !mso]><!-->
            <table role="presentation" cellspacing="0" cellpadding="0" border="0">
              <tr>
                <td align="center" bgcolor="{_C3}"
                    style="background-color:{_C3}; background:linear-gradient(135deg,{_C2} 0%,{_C3} 60%,{_C4} 100%);
                           border-radius:30px;">
                  <a href="{cta_url}" target="_blank"
                     style="display:inline-block; padding:15px 46px; font-size:14px; font-weight:700;
                            color:#ffffff; text-decoration:none; letter-spacing:0.6px;
                            font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;">{cta_text}</a>
                </td>
              </tr>
            </table>
            <!--<![endif]-->
          </td>
        </tr>

        <!-- DIVIDER -->
        <tr>
          <td style="padding:0 36px;">
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
              <tr>
                <td style="border-top:1px solid #e2e8f0; height:1px; font-size:0; line-height:0;">&nbsp;</td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- SIGNATURE -->
        <tr>
          <td style="padding:26px 36px 22px 36px; background:#ffffff;">
            <table role="presentation" cellspacing="0" cellpadding="0" border="0">
              <tr>
                <!-- Avatar circle -->
                <td style="vertical-align:top; padding-right:18px; width:64px;">
                  <table role="presentation" cellspacing="0" cellpadding="0" border="0">
                    <tr>
                      <td align="center" bgcolor="{_C2}" width="54" height="54"
                          style="width:54px; height:54px; border-radius:50%;
                                 background-color:{_C2}; background:linear-gradient(135deg,{_C2} 0%,{_C4} 100%);
                                 font-size:22px; font-weight:700; color:#ffffff;
                                 text-align:center; line-height:54px;
                                 font-family:'Segoe UI',sans-serif;">{sig_initial}</td>
                    </tr>
                  </table>
                </td>
                <!-- Name + contact details -->
                <td style="vertical-align:top;">
                  <p style="margin:0 0 3px 0; font-size:11px; color:#94a3b8; letter-spacing:1.2px;
                             text-transform:uppercase; font-family:'Segoe UI',sans-serif;">Warm regards,</p>
                  <p style="margin:0 0 1px 0; font-size:17px; font-weight:700; color:{_C2};
                             font-family:'Segoe UI',sans-serif;">{sig_name}</p>
                  {title_row}
                  <p style="margin:0 0 10px 0; font-size:12px; font-weight:600; color:{_C3};
                             font-family:'Segoe UI',sans-serif;">Blue Chip Informatics Pvt. Ltd.</p>
                  <table role="presentation" cellspacing="0" cellpadding="0" border="0">
                    <tr>
                      <td style="padding:2px 0; font-size:12px; color:#475569; font-family:'Segoe UI',sans-serif;">
                        &#9990;&ensp;<a href="tel:+917899774088" style="color:#475569; text-decoration:none;">{_BCI_PHONE}</a>
                      </td>
                    </tr>
                    <tr>
                      <td style="padding:2px 0; font-size:12px; color:#475569; font-family:'Segoe UI',sans-serif;">
                        &#9993;&ensp;<a href="mailto:{_BCI_EMAIL}" style="color:{_C3}; text-decoration:none;">{_BCI_EMAIL}</a>
                      </td>
                    </tr>
                    <tr>
                      <td style="padding:2px 0; font-size:12px; color:#475569; font-family:'Segoe UI',sans-serif;">
                        &#127760;&ensp;<a href="https://{_BCI_WEBSITE}" target="_blank" style="color:{_C3}; text-decoration:none;">{_BCI_WEBSITE}</a>
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- FOOTER -->
        <tr>
          <td bgcolor="{_C1}"
              style="background-color:{_C1}; background:linear-gradient(135deg,{_C1} 0%,{_C2} 55%,{_C3} 100%);
                     padding:22px 36px 18px 36px;">
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
              <tr>
                <td align="center">
                  <p style="margin:0 0 8px 0; font-size:12px; font-weight:600;
                             color:#ffffff; letter-spacing:0.5px;
                             font-family:'Segoe UI',sans-serif;">Blue Chip Informatics Private Limited</p>
                  <p style="margin:0 0 8px 0; font-size:11px; color:#aec6e8;
                             font-family:'Segoe UI',sans-serif; line-height:1.7;">
                    <a href="tel:+917899774088" style="color:#aec6e8; text-decoration:none;">{_BCI_PHONE}</a>
                    &nbsp;&bull;&nbsp;
                    <a href="https://{_BCI_WEBSITE}" target="_blank" style="color:#aec6e8; text-decoration:none;">{_BCI_WEBSITE}</a>
                    &nbsp;&bull;&nbsp;
                    <a href="mailto:{_BCI_EMAIL}" style="color:#aec6e8; text-decoration:none;">{_BCI_EMAIL}</a>
                  </p>
                  <p style="margin:0; font-size:10px; color:#7a99bb;
                             font-family:'Segoe UI',sans-serif; line-height:1.6;">
                    &copy; {year} Blue Chip Informatics Private Limited. All rights reserved.<br>
                    Generated by TranscriptAI Sales Assistant.
                  </p>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- BOTTOM ACCENT STRIPE -->
        <tr>
          <td height="4" bgcolor="{_C2}"
              style="background-color:{_C2}; background:linear-gradient(90deg,{_C2} 0%,{_C3} 50%,{_C4} 100%);
                     height:4px; font-size:0; line-height:0; mso-line-height-rule:exactly;">&nbsp;</td>
        </tr>

      </table>
      <!-- /EMAIL CARD -->

    </td>
  </tr>
</table>
<!-- /OUTER WRAPPER -->

</body>
</html>"""

    return html


def _text_to_html(text: str) -> str:
    """Convert LLM plain-text body to styled HTML paragraphs."""
    if not text or not text.strip():
        return (
            '<p style="margin:0; font-size:15px; color:#374151; line-height:1.75; '
            "font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;\">"
            "Thank you for your time. We look forward to connecting with you.</p>"
        )

    lines = text.strip().split("\n")
    html_parts = []
    skip_rest = False

    for line in lines:
        line = line.strip()
        if not line:
            continue
        if skip_rest:
            continue

        lower = line.lower().rstrip(",").strip()
        if lower in (
            "best regards", "warm regards", "kind regards", "regards",
            "sincerely", "thank you", "thanks", "cheers", "best",
            "yours sincerely", "yours truly", "with appreciation",
            "with kind regards", "with warm regards",
        ):
            skip_rest = True
            continue

        # Greeting line — larger, bolder
        if len(html_parts) == 0 and (
            line.startswith("Hi ") or line.startswith("Hello ") or
            line.startswith("Dear ") or line.startswith("Hey ")
        ):
            html_parts.append(
                '<p style="margin:0 0 22px 0; font-size:17px; font-weight:600; '
                "color:#1e293b; line-height:1.6; font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;\">"
                + _escape(line) + "</p>"
            )
            continue

        html_parts.append(
            '<p style="margin:0 0 16px 0; font-size:15px; color:#374151; '
            "line-height:1.75; font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;\">"
            + _escape(line) + "</p>"
        )

    if not html_parts:
        return '<p style="margin:0; font-size:15px; color:#374151;">Thank you for your time.</p>'
    return "\n".join(html_parts)


def _escape(text: str) -> str:
    """Basic HTML escaping."""
    return (
        text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
    )
