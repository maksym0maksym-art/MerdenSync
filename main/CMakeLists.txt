idf_component_register(
    SRCS "main.cxx" "kernel/shell.cxx" "drivers/serial.cxx" "drivers/led.cxx"
    INCLUDE_DIRS "." "kernel"
    REQUIRES driver esp_timer esp_system
)