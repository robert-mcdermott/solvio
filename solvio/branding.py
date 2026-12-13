"""Deployment-wide, public app identity. Only administrators can edit it."""

import re
from io import BytesIO

from django import forms
from django.db.models.functions import Length
from django.http import Http404, HttpResponse
from django.views.decorators.http import require_GET
from PIL import Image

from .models import Branding


def luminance(hex_color):
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(
        weight * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
        for c, weight in zip(channels, (0.2126, 0.7152, 0.0722), strict=True)
    )


def clean_logo(upload):
    if upload.size > 2 * 1024 * 1024:
        raise forms.ValidationError("Use an image up to 2 MB.")
    try:
        with Image.open(upload, formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width > 2400 or image.height > 1200 or getattr(image, "is_animated", False):
                raise forms.ValidationError("Use a still image up to 2400 by 1200 pixels.")
            image.thumbnail((640, 160))
            clean = image.convert("RGBA")
            clean.info.clear()
            result = BytesIO()
            clean.save(result, format="PNG")
            return result.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise forms.ValidationError("Use a valid PNG, JPEG or WebP image.") from exc


class BrandingForm(forms.ModelForm):
    upload_light = forms.FileField(label="Logo for light backgrounds", required=False)
    upload_dark = forms.FileField(label="Logo for dark backgrounds", required=False)
    remove_light = forms.BooleanField(label="Remove light logo", required=False)
    remove_dark = forms.BooleanField(label="Remove dark logo", required=False)

    class Meta:
        model = Branding
        fields = ("organization", "palette", "light_accent", "dark_accent")
        help_texts = {
            "organization": "Public name for this deployment. Leave blank for Solvio.",
            "palette": "Default for everyone. Each browser can choose a different palette.",
            "light_accent": "Optional dark accent for light backgrounds, e.g. #224FA1.",
            "dark_accent": "Optional bright accent for dark backgrounds, e.g. #96BFFF.",
        }

    def clean(self):
        values = super().clean()
        for mode, background in [("light", "#edf0f5"), ("dark", "#273346")]:
            key = mode + "_accent"
            accent = values.get(key)
            if accent:
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
                    self.add_error(key, "Use a six-digit hex color starting with #.")
                else:
                    a, b = sorted([luminance(background), luminance(accent)])
                    if (b + 0.05) / (a + 0.05) < 4.5:
                        self.add_error(
                            key,
                            "Insufficient contrast. Use a "
                            + ("darker" if mode == "light" else "lighter")
                            + " color.",
                        )
            upload = values.get("upload_" + mode)
            if values.get("remove_" + mode):
                if upload:
                    self.add_error("upload_" + mode, "Choose a replacement or remove the logo.")
                else:
                    setattr(self.instance, mode + "_logo", b"")
            elif upload:
                try:
                    setattr(self.instance, mode + "_logo", clean_logo(upload))
                except forms.ValidationError as exc:
                    self.add_error("upload_" + mode, exc)
        return values


def public_brand():
    # Avoid transferring image bytes on every workspace refresh.
    brand = (
        Branding.objects.filter(pk=1)
        .defer("light_logo", "dark_logo")
        .annotate(light_size=Length("light_logo"), dark_size=Length("dark_logo"))
        .first()
    )
    if not brand:
        return {}
    return {
        "name": brand.organization,
        "palette": brand.palette,
        "light": brand.light_accent,
        "dark": brand.dark_accent,
        "lightLogo": bool(brand.light_size),
        "darkLogo": bool(brand.dark_size),
        "revision": int(brand.updated.timestamp() * 1_000_000),
    }


@require_GET
def logo(request, mode):
    if mode not in ("light", "dark"):
        raise Http404
    data = Branding.objects.filter(pk=1).values_list(mode + "_logo", flat=True).first()
    if not data:
        raise Http404
    return HttpResponse(
        bytes(data),
        content_type="image/png",
        headers={"Cache-Control": "no-cache", "Cross-Origin-Resource-Policy": "same-origin"},
    )
