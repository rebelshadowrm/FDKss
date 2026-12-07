#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <audioclient.h>
#include <audiopolicy.h>
#include <endpointvolume.h>
#include <mmdeviceapi.h>
#include <wrl/client.h>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string_view>

using Microsoft::WRL::ComPtr;

struct ScopedHandle {
    HANDLE value{};
    ~ScopedHandle() { if (value) CloseHandle(value); }
};
struct Apartment {
    HRESULT status=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    ~Apartment() { if (SUCCEEDED(status)) CoUninitialize(); }
};
struct Summary {
    unsigned endpoints{}, sessions{}, active{}, cross_process{}, skipped_attribution{}, incomplete_endpoints{};
    unsigned state_known{}, volume_known{}, muted{}, active_volume_known{}, active_muted{}, meter_known{};
    float maximum_peak{};
};

template<class Number> bool parse(std::string_view input, Number &out) {
    const auto parsed=std::from_chars(input.data(),input.data()+input.size(),out);
    return parsed.ec==std::errc{} && parsed.ptr==input.data()+input.size() && out!=0;
}

bool same_process(HANDLE process,std::uint64_t expected) {
    FILETIME opened{}, exited{}, kernel{}, user{};
    return process && WaitForSingleObject(process,0)==WAIT_TIMEOUT &&
        GetProcessTimes(process,&opened,&exited,&kernel,&user) &&
        ((std::uint64_t{opened.dwHighDateTime}<<32)|opened.dwLowDateTime)==expected;
}

void capture_endpoint(IMMDevice *device,DWORD selected,Summary &result) {
    ComPtr<IAudioSessionManager2> manager;
    ComPtr<IAudioSessionEnumerator> sessions;
    int count=0;
    if (FAILED(device->Activate(__uuidof(IAudioSessionManager2),CLSCTX_INPROC_SERVER,nullptr,
                                reinterpret_cast<void **>(manager.GetAddressOf()))) ||
        FAILED(manager->GetSessionEnumerator(sessions.GetAddressOf())) ||
        FAILED(sessions->GetCount(&count)) || count<0 || count>512) {
        ++result.incomplete_endpoints;
        return;
    }
    for (int i=0;i<count;++i) {
        ComPtr<IAudioSessionControl> control;
        ComPtr<IAudioSessionControl2> attributed;
        DWORD pid=0;
        if (FAILED(sessions->GetSession(i,control.GetAddressOf())) || FAILED(control.As(&attributed))) {
            ++result.skipped_attribution;
            continue;
        }
        const auto status=attributed->GetProcessId(&pid);
        constexpr HRESULT no_single_process=AUDCLNT_SUCCESS(0x00d);
        if (status==no_single_process) {
            if (pid==selected) ++result.cross_process;
            continue;
        }
        if (status!=S_OK) {
            ++result.skipped_attribution;
            continue;
        }
        if (pid!=selected) continue;
        ++result.sessions;
        AudioSessionState state{};
        const bool has_state=SUCCEEDED(control->GetState(&state)) &&
            (state==AudioSessionStateInactive || state==AudioSessionStateActive || state==AudioSessionStateExpired);
        const bool active=has_state && state==AudioSessionStateActive;
        if (has_state) ++result.state_known;
        if (active) ++result.active;
        ComPtr<ISimpleAudioVolume> volume;
        BOOL muted=FALSE;
        if (SUCCEEDED(control.As(&volume)) && SUCCEEDED(volume->GetMute(&muted))) {
            ++result.volume_known;
            if (active) ++result.active_volume_known;
            if (muted) ++result.muted;
            if (muted && active) ++result.active_muted;
        }
        ComPtr<IAudioMeterInformation> meter;
        float peak=0;
        if (SUCCEEDED(control.As(&meter)) && SUCCEEDED(meter->GetPeakValue(&peak)) &&
            std::isfinite(peak) && peak>=0 && peak<=1) {
            ++result.meter_known;
            if (peak>result.maximum_peak) result.maximum_peak=peak;
        }
    }
}

int main(int argc,char **argv) {
    DWORD pid=0;
    std::uint64_t created=0;
    if (argc!=3 || !parse(argv[1],pid) || !parse(argv[2],created)) return 2;
    ScopedHandle process{OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION|SYNCHRONIZE,FALSE,pid)};
    if (!same_process(process.value,created)) {
        std::cout << "{\"status\":\"refused\",\"reason\":\"process identity differs\"}\n";
        return 2;
    }
    Apartment apartment;
    ComPtr<IMMDeviceEnumerator> enumerator;
    ComPtr<IMMDeviceCollection> devices;
    Summary result;
    if (FAILED(apartment.status) ||
        FAILED(CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&enumerator))) ||
        FAILED(enumerator->EnumAudioEndpoints(eRender,DEVICE_STATE_ACTIVE,devices.GetAddressOf())) ||
        FAILED(devices->GetCount(&result.endpoints)) || result.endpoints>64) {
        std::cout << "{\"status\":\"refused\",\"reason\":\"render endpoint enumeration failed\"}\n";
        return 2;
    }
    for (unsigned i=0;i<result.endpoints;++i) {
        ComPtr<IMMDevice> device;
        if (FAILED(devices->Item(i,device.GetAddressOf()))) {
            ++result.incomplete_endpoints;
            continue;
        }
        capture_endpoint(device.Get(),pid,result);
    }
    if (!same_process(process.value,created)) {
        std::cout << "{\"status\":\"refused\",\"reason\":\"process identity changed\"}\n";
        return 2;
    }
    std::cout << "{\"status\":\"recorded\",\"pid\":"<<pid<<",\"creation_filetime\":"<<created
              <<",\"endpoint_count\":"<<result.endpoints<<",\"matched_sessions\":"<<result.sessions
              <<",\"active_sessions\":"<<result.active<<",\"cross_process_matches\":"<<result.cross_process
              <<",\"unavailable_attributions\":"<<result.skipped_attribution
              <<",\"incomplete_endpoints\":"<<result.incomplete_endpoints
              <<",\"known_states\":"<<result.state_known
              <<",\"volume_states\":"<<result.volume_known<<",\"muted_sessions\":"<<result.muted
              <<",\"active_volume_states\":"<<result.active_volume_known<<",\"muted_active_sessions\":"<<result.active_muted
              <<",\"peak_meters\":"<<result.meter_known<<",\"maximum_peak\":";
    if (result.meter_known) std::cout << std::setprecision(std::numeric_limits<float>::max_digits10) << result.maximum_peak;
    else std::cout << "null";
    std::cout << "}\n";
}
