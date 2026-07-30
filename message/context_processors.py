from .message import Message



def message(request):
    return {'message': Message(request)}