import base64
from io import BytesIO

import qrcode
from qrcode.image.svg import SvgPathImage


def to_data_uri(value: str) -> str:
    code = qrcode.QRCode(box_size=8, border=4)
    code.add_data(value)
    code.make(fit=True)
    image = code.make_image(image_factory=SvgPathImage)
    output = BytesIO()
    image.save(output)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"
