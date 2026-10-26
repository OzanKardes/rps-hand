# pi/

Runs on the Raspberry Pi 5: captures camera frames, preprocesses them, runs the
CNN to predict the throw before it lands, and sends the prediction to the Bela
over UART.

Planned files:
- `capture` – camera frame grabbing at ~120 fps
- `preprocess` – crop / resize / normalise frames for the model
- `inference` – load exported model and predict the throw
- `uart_send` – send predictions to the Bela
- `main` – ties the pipeline together
- `requirements.txt` – Python dependencies for the Pi
