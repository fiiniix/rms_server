



class Message():
    """Abase Message class, providing some default behaviours that can be inheritef or overrided, as necessary."""

    def __init__(self, request):
        self.session=request.session
        message = self.session.get('skey')
        if 'skey' not in request.session:
            message = self.session['skey'] = {}
        self.message = message