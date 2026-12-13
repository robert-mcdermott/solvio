def admin_referrer_policy(get_response):
    def middleware(request):
        response = get_response(request)
        # Chromium sends Origin: null on native form posts under no-referrer.
        # Django admin needs the same-origin information for CSRF validation.
        match = request.resolver_match
        if match and match.namespace == "admin":
            response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    return middleware
