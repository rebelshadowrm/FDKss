#pragma once

#include "fdkss/api.h"
#include <cmath>
#include <cstddef>

namespace conditional_scale {
inline bool arguments(const fdkss_value *args,std::size_t count,double &expected,float &replacement) {
    if(!args || count!=2 ||
       (args[0].type!=FDKSS_NUMBER && args[0].type!=FDKSS_INTEGER) ||
       (args[1].type!=FDKSS_NUMBER && args[1].type!=FDKSS_INTEGER))return false;
    expected=args[0].type==FDKSS_INTEGER ? static_cast<double>(args[0].integer) : args[0].number;
    const double value=args[1].type==FDKSS_INTEGER ? static_cast<double>(args[1].integer) : args[1].number;
    if(!std::isfinite(expected) || !std::isfinite(value) || value<0.25 || value>2.0)return false;
    replacement=static_cast<float>(value);
    return true;
}
inline int emit_result(fdkss_result_fn emit,void *sink,bool applied,float previous,float value) {
    fdkss_value row{};
    row.type=FDKSS_BOOLEAN;row.boolean=applied;if(emit(sink,&row))return 1;
    row.type=FDKSS_NUMBER;row.number=previous;if(emit(sink,&row))return 1;
    row.number=value;return emit(sink,&row);
}
}
