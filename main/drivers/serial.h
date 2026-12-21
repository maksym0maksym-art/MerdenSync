#pragma once

namespace serial {
void init();
void send(const char* text);
void flush();
bool readLine(const char*& line, bool& overflow);
}
