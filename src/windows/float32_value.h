#pragma once
#include <bit>
#include <cstdint>

namespace float32_value {
inline bool finite(float value) {
    return (std::bit_cast<std::uint32_t>(value)&0x7f800000u)!=0x7f800000u;
}
// Integer classification/widening preserves subnormals and signed zero even
// when the game's MXCSR uses DAZ/FTZ. Never change the game's floating mode.
inline double number(float value) {
    const auto raw=std::bit_cast<std::uint32_t>(value);
    const auto exponent=(raw>>23)&255u,mantissa=raw&0x7fffffu;
    const std::uint64_t sign=static_cast<std::uint64_t>(raw&0x80000000u)<<32;
    std::uint64_t bits=sign;
    if(exponent==255)bits|=0x7ff0000000000000ull|(static_cast<std::uint64_t>(mantissa)<<29);
    else if(exponent)bits|=(static_cast<std::uint64_t>(exponent+896)<<52)|(static_cast<std::uint64_t>(mantissa)<<29);
    else if(mantissa) {
        const auto high=31u-static_cast<unsigned>(std::countl_zero(mantissa));
        bits|=(static_cast<std::uint64_t>(high+874)<<52)|
            (static_cast<std::uint64_t>(mantissa-(1u<<high))<<(52-high));
    }
    return std::bit_cast<double>(bits);
}
}
