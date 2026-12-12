// Portions adapted from CEF's tests/cefsimple/cefsimple_linux.cc.
// Copyright (c) 2013 The Chromium Embedded Framework Authors. All rights
// reserved. The adapted portions are governed by a BSD-style license.
// See ../LICENSE-CEF.txt for the full terms.
// CRS-authored portions: MPL-2.0 (see ../../LICENSE).

#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <mutex>
#include <memory>
#include "pcm_transport.h"
#include <optional>
#include <sstream>
#include <utility>
#include <string>
#include <thread>
#if defined(__linux__)
#include <X11/Xlib.h>
#endif

#include "shared_framebuffer.h"

#include "include/base/cef_callback.h"
#include "include/base/cef_compiler_specific.h"
#include "include/base/cef_logging.h"
#include "include/cef_app.h"
#if defined(_WIN32)
#include "include/cef_sandbox_win.h"
#endif
#include "include/cef_audio_handler.h"
#include "include/cef_browser.h"
#include "include/cef_client.h"
#include "include/cef_command_line.h"
#include "include/cef_context_menu_handler.h"
#include "include/cef_devtools_message_observer.h"
#include "include/cef_menu_model.h"
#include "include/cef_parser.h"
#include "include/cef_render_handler.h"
#include "include/cef_request_handler.h"
#include "include/cef_resource_request_handler.h"
#include "html_package_requests.h"
#include "crs_view_state_js.h"
#include "include/cef_task.h"
#include "include/cef_version.h"
#include "include/wrapper/cef_closure_task.h"
#include "include/wrapper/cef_helpers.h"

namespace {

// Private Qt->CEF input protocol modifier bits. These intentionally do not
// depend on Qt enum values or CEF enum values.
constexpr int kInputShift  = 1 << 0;
constexpr int kInputCtrl   = 1 << 1;
constexpr int kInputAlt    = 1 << 2;
constexpr int kInputMeta   = 1 << 3;
constexpr int kInputKeypad = 1 << 4;
constexpr int kInputRepeat = 1 << 5;
constexpr int kInputLeft   = 1 << 8;
constexpr int kInputMiddle = 1 << 9;
constexpr int kInputRight  = 1 << 10;

#if defined(__linux__)
int XErrorHandlerImpl(Display* display, XErrorEvent* event) {
  LOG(WARNING) << "X error received: type " << event->type
               << ", serial " << event->serial
               << ", error_code " << static_cast<int>(event->error_code)
               << ", request_code " << static_cast<int>(event->request_code)
               << ", minor_code " << static_cast<int>(event->minor_code);
  return 0;
}

int XIOErrorHandlerImpl(Display* display) {
  return 0;
}

#endif

int ParseIntSwitch(CefRefPtr<CefCommandLine> command_line,
                   const std::string& name,
                   int fallback) {
  if (!command_line->HasSwitch(name)) {
    return fallback;
  }

  const std::string value =
      command_line->GetSwitchValue(name).ToString();
  if (value.empty()) {
    return fallback;
  }

  char* end = nullptr;
  const long parsed = std::strtol(value.c_str(), &end, 10);
  if (end == value.c_str() || *end != '\0' || parsed <= 0) {
    return fallback;
  }

  return static_cast<int>(parsed);
}

int ToCefModifiers(int input_modifiers) {
  int modifiers = 0;

  if (input_modifiers & kInputShift) {
    modifiers |= EVENTFLAG_SHIFT_DOWN;
  }
  if (input_modifiers & kInputCtrl) {
    modifiers |= EVENTFLAG_CONTROL_DOWN;
  }
  if (input_modifiers & kInputAlt) {
    modifiers |= EVENTFLAG_ALT_DOWN;
  }
  if (input_modifiers & kInputMeta) {
    modifiers |= EVENTFLAG_COMMAND_DOWN;
  }
  if (input_modifiers & kInputKeypad) {
    modifiers |= EVENTFLAG_IS_KEY_PAD;
  }
  if (input_modifiers & kInputRepeat) {
    modifiers |= EVENTFLAG_IS_REPEAT;
  }
  if (input_modifiers & kInputLeft) {
    modifiers |= EVENTFLAG_LEFT_MOUSE_BUTTON;
  }
  if (input_modifiers & kInputMiddle) {
    modifiers |= EVENTFLAG_MIDDLE_MOUSE_BUTTON;
  }
  if (input_modifiers & kInputRight) {
    modifiers |= EVENTFLAG_RIGHT_MOUSE_BUTTON;
  }

  return modifiers;
}

cef_mouse_button_type_t ToCefMouseButton(int button) {
  switch (button) {
    case 2:
      return MBT_MIDDLE;
    case 3:
      return MBT_RIGHT;
    case 1:
    default:
      return MBT_LEFT;
  }
}

using crs_frame::SharedFrameBuffer;

class OsrClient final : public CefClient,
                        public CefLifeSpanHandler,
                        public CefLoadHandler,
                        public CefRenderHandler,
                        public CefContextMenuHandler,
                        public CefRequestHandler,
                        public CefResourceRequestHandler,
                        public CefAudioHandler,
                        public CefDevToolsMessageObserver {
 public:
  OsrClient(std::string frame_path, int width, int height,
            bool package_only, std::string package_root_url,
            int audio_port, std::string audio_token)
      : frame_path_(std::move(frame_path)),
        width_(width),
        height_(height),
        package_only_(package_only) {
    if (audio_port > 0) {
      audio_transport_ = std::make_unique<crs_audio::Transport>(audio_port, std::move(audio_token));
      audio_transport_->Begin();
    }
    if (package_only_) {
      auto root = crs_html_package::PackageRoot(package_root_url);
      if (root) package_root_ = *root;
    }
  }

  CefRefPtr<CefAudioHandler> GetAudioHandler() override {
    return audio_transport_ ? this : nullptr;
  }
  bool GetAudioParameters(CefRefPtr<CefBrowser>, CefAudioParameters& params) override {
    params.channel_layout = CEF_CHANNEL_LAYOUT_STEREO;
    params.sample_rate = 48000;
    params.frames_per_buffer = 480;
    return true;
  }
  void OnAudioStreamStarted(CefRefPtr<CefBrowser>, const CefAudioParameters& params, int channels) override {
    audio_format_ok_ = params.sample_rate == 48000 && channels == 2;
    crs_audio::Packet packet;
    packet.type = audio_format_ok_ ? crs_audio::Start : crs_audio::Error;
    packet.generation = ++audio_generation_;
    audio_transport_->Push(std::move(packet));
    std::cout << "[CEF Audio] STREAM_START generation=" << audio_generation_.load()
              << " rate=" << params.sample_rate << " channels=" << channels << std::endl;
  }
  void OnAudioStreamPacket(CefRefPtr<CefBrowser>, const float** data, int frames, int64_t pts) override {
    if (!audio_format_ok_) return;
    auto packet = crs_audio::MakePcm(audio_generation_.load(), data, frames, pts);
    if (!packet.type) {
      packet.type = crs_audio::Error;
      packet.generation = audio_generation_.load();
    }
    audio_transport_->Push(std::move(packet));
  }
  void OnAudioStreamStopped(CefRefPtr<CefBrowser>) override {
    audio_format_ok_ = false;
    crs_audio::Packet packet;
    packet.type = crs_audio::Stop;
    packet.generation = audio_generation_.load();
    audio_transport_->Push(std::move(packet));
  }
  void OnAudioStreamError(CefRefPtr<CefBrowser>, const CefString&) override {
    audio_format_ok_ = false;
    crs_audio::Packet packet;
    packet.type = crs_audio::Error;
    packet.generation = audio_generation_.load();
    audio_transport_->Push(std::move(packet));
    std::cerr << "[CEF Audio] STREAM_ERROR" << std::endl;
  }

  bool InitializeFrameBuffer() {
    return frame_buffer_.Open(frame_path_, width_, height_);
  }

  CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override { return this; }
  CefRefPtr<CefLoadHandler> GetLoadHandler() override { return this; }
  CefRefPtr<CefRenderHandler> GetRenderHandler() override { return this; }
  CefRefPtr<CefContextMenuHandler> GetContextMenuHandler() override {
    return this;
  }
  CefRefPtr<CefRequestHandler> GetRequestHandler() override {
    return package_only_ ? this : nullptr;
  }

  void OnBeforeContextMenu(CefRefPtr<CefBrowser> browser,
                           CefRefPtr<CefFrame> frame,
                           CefRefPtr<CefContextMenuParams> params,
                           CefRefPtr<CefMenuModel> model) override {
    CEF_REQUIRE_UI_THREAD();
    context_frame_ = frame;
    context_selection_ = params->GetSelectionText().ToString();
    std::cout << "[CEF OSR] CONTEXT_MENU editable="
              << (params->IsEditable() ? 1 : 0)
              << " selection="
              << (!context_selection_.empty() ? 1 : 0)
              << std::endl;
    // Qt owns the Preview menu. An empty CEF model prevents the default
    // native menu attempt, which cannot run without an OSR window handle.
    model->Clear();
  }

  bool OnBeforeBrowse(CefRefPtr<CefBrowser> browser,
                      CefRefPtr<CefFrame> frame,
                      CefRefPtr<CefRequest> request,
                      bool user_gesture, bool is_redirect) override {
    return package_only_ && !Allowed(request->GetURL().ToString());
  }

  bool OnOpenURLFromTab(CefRefPtr<CefBrowser> browser,
                        CefRefPtr<CefFrame> frame,
                        const CefString& target_url,
                        cef_window_open_disposition_t disposition,
                        bool user_gesture) override {
    return package_only_ && !Allowed(target_url.ToString());
  }

  CefRefPtr<CefResourceRequestHandler> GetResourceRequestHandler(
      CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame,
      CefRefPtr<CefRequest> request, bool is_navigation,
      bool is_download, const CefString& request_initiator,
      bool& disable_default_handling) override {
    return package_only_ ? this : nullptr;
  }

  ReturnValue OnBeforeResourceLoad(
      CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame,
      CefRefPtr<CefRequest> request,
      CefRefPtr<CefCallback> callback) override {
    if (!Allowed(request->GetURL().ToString())) {
      std::cerr << "[CEF OSR] PACKAGE_RESOURCE_BLOCKED url="
                << request->GetURL().ToString() << std::endl;
      return RV_CANCEL;
    }
    return RV_CONTINUE;
  }

  void OnResourceRedirect(CefRefPtr<CefBrowser> browser,
                          CefRefPtr<CefFrame> frame,
                          CefRefPtr<CefRequest> request,
                          CefRefPtr<CefResponse> response,
                          CefString& new_url) override {
    if (!Allowed(new_url.ToString())) {
      std::cerr << "[CEF OSR] PACKAGE_REDIRECT_BLOCKED url="
                << new_url.ToString() << std::endl;
      new_url = "about:blank";
    }
  }

  void GetViewRect(CefRefPtr<CefBrowser> browser, CefRect& rect) override {
    rect = CefRect(0, 0, width_, height_);
  }

  void OnPaint(CefRefPtr<CefBrowser> browser,
               PaintElementType type,
               const RectList& dirtyRects,
               const void* buffer,
               int width,
               int height) override {
    if (type != PET_VIEW) {
      return;
    }
    frame_buffer_.Write(buffer, width, height);
    if (queue_thumbnail_repaint_) {
      const auto [request, fence] = *queue_thumbnail_repaint_;
      const auto sequence = frame_buffer_.sequence();
      if (sequence > fence) {
        queue_thumbnail_repaint_.reset();
        std::cout << "[CEF OSR] QUEUE_REPAINT_PAINT request=" << request
                  << " sequence=" << sequence << std::endl;
      }
    }
  }

  bool OnBeforePopup(CefRefPtr<CefBrowser> browser,
                     CefRefPtr<CefFrame> frame,
#if CHROME_VERSION_BUILD >= 6834
                     int popup_id,
#endif
                     const CefString& target_url,
                     const CefString& target_frame_name,
                     cef_window_open_disposition_t target_disposition,
                     bool user_gesture,
                     const CefPopupFeatures& popupFeatures,
                     CefWindowInfo& windowInfo,
                     CefRefPtr<CefClient>& client,
                     CefBrowserSettings& settings,
                     CefRefPtr<CefDictionaryValue>& extra_info,
                     bool* no_javascript_access) override {
    CEF_REQUIRE_UI_THREAD();

    std::cout << "[CEF OSR] POPUP_BLOCKED"
#if CHROME_VERSION_BUILD >= 6834
              << " popup_id=" << popup_id
#endif
              << " url=" << target_url.ToString()
              << " frame=" << target_frame_name.ToString()
              << " disposition=" << static_cast<int>(target_disposition)
              << " user_gesture=" << (user_gesture ? 1 : 0)
              << std::endl;

    // Returning true cancels popup creation before a new browser exists.
    return true;
  }

  void OnAfterCreated(CefRefPtr<CefBrowser> browser) override {
    CEF_REQUIRE_UI_THREAD();
    browser_ = browser;
    media_observer_ = browser_->GetHost()->AddDevToolsMessageObserver(this);
    if (audio_transport_) browser_->GetHost()->SetAudioMuted(true);

    std::cout << "[CEF OSR] READY browser_id="
              << browser->GetIdentifier()
              << " size=" << width_ << "x" << height_
              << " input=preview-only"
              << std::endl;

    StartCommandReader();
  }

  void OnLoadStart(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame,
                   TransitionType transition_type) override {
    CEF_REQUIRE_UI_THREAD();
    if (frame->IsMain()) {
      ++operator_document_;
      operator_request_ = 0;
      queue_thumbnail_repaint_.reset();
    }
  }

  void OnLoadEnd(CefRefPtr<CefBrowser> browser,
                 CefRefPtr<CefFrame> frame,
                 int httpStatusCode) override {
    if (frame) {
      ApplyAudioVolumeToFrame(frame);
    }

    if (frame && frame->IsMain()) {
      const std::string completed_url = frame->GetURL().ToString();
      std::cout << "[CEF OSR] LOAD_END status=" << httpStatusCode
                << " url=" << completed_url << std::endl;
      if (package_only_ && completed_url == "about:blank") {
        if (pending_package_) {
          auto next = std::move(*pending_package_);
          pending_package_.reset();
          SetRoot(next.first);
          frame->LoadURL(next.second);
        } else {
          SetRoot({});
        }
      }
    }
  }

  void OnLoadError(CefRefPtr<CefBrowser> browser,
                   CefRefPtr<CefFrame> frame,
                   ErrorCode errorCode,
                   const CefString& errorText,
                   const CefString& failedUrl) override {
    if (errorCode == ERR_ABORTED) {
      return;
    }

    std::cerr << "[CEF OSR] LOAD_ERROR code=" << errorCode
              << " text=" << errorText.ToString()
              << " url=" << failedUrl.ToString()
              << std::endl;
  }

  void OnBeforeClose(CefRefPtr<CefBrowser> browser) override {
    CEF_REQUIRE_UI_THREAD();
    context_frame_ = nullptr;
    context_selection_.clear();
    media_observer_ = nullptr;
    browser_ = nullptr;
    std::cout << "[CEF OSR] CLOSED" << std::endl;
    CefQuitMessageLoop();
  }

  void CloseOnUI() {
    CEF_REQUIRE_UI_THREAD();
    if (browser_) {
      browser_->GetHost()->CloseBrowser(true);
    } else {
      CefQuitMessageLoop();
    }
  }

  void LoadOnUI(std::string url) {
    CEF_REQUIRE_UI_THREAD();
    ++operator_document_; operator_request_ = 0;
    if (!browser_) return;
    if (!package_only_) {
      browser_->GetMainFrame()->LoadURL(url);
      return;
    }
    if (url != "about:blank") return;
    pending_package_.reset();
    browser_->GetMainFrame()->LoadURL("about:blank");
  }

  void LoadPackageOnUI(std::string root_url, std::string url) {
    CEF_REQUIRE_UI_THREAD();
    ++operator_document_; operator_request_ = 0;
    if (!package_only_ || !browser_) return;
    auto root = crs_html_package::PackageRoot(root_url);
    if (!root || !crs_html_package::RequestAllowed(url, *root)) {
      std::cerr << "[CEF OSR] PACKAGE_LOAD_BLOCKED url="
                << url << std::endl;
      LoadOnUI("about:blank");
      return;
    }
    const auto current = browser_->GetMainFrame()->GetURL().ToString();
    if (current == "about:blank" && GetRoot().empty()) {
      SetRoot(*root);
      browser_->GetMainFrame()->LoadURL(url);
    } else {
      pending_package_ = std::make_pair(*root, std::move(url));
      browser_->GetMainFrame()->LoadURL("about:blank");
    }
  }

  void HiddenOnUI(bool hidden) {
    CEF_REQUIRE_UI_THREAD();
    if (hidden) queue_thumbnail_repaint_.reset();
    if (browser_) {
      browser_->GetHost()->WasHidden(hidden);
    }
  }

  void QueueThumbnailRepaintOnUI(uint64_t request) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_) return;
    const auto fence = frame_buffer_.sequence();
    queue_thumbnail_repaint_.emplace(request, fence);
    std::cout << "[CEF OSR] QUEUE_REPAINT_FENCE " << request
              << " " << fence << std::endl;
    browser_->GetHost()->Invalidate(PET_VIEW);
  }

  void FocusOnUI(bool focused) {
    CEF_REQUIRE_UI_THREAD();
    if (browser_) {
      browser_->GetHost()->SetFocus(focused);
    }
  }

  void AudioMutedOnUI(bool muted) {
    CEF_REQUIRE_UI_THREAD();
    if (browser_) {
      browser_->GetHost()->SetAudioMuted(audio_transport_ ? true : muted);
    }
  }

  void ApplyAudioVolumeToFrame(
      CefRefPtr<CefFrame> frame) {
    CEF_REQUIRE_UI_THREAD();

    // Captured PCM is scaled once by the shared Qt Presentation sink.
    // Preserve package-authored media/WebAudio gain inside the browser.
    if (!frame || audio_transport_) {
      return;
    }

    const double volume =
        static_cast<double>(audio_volume_percent_) / 100.0;

    std::ostringstream script;
    script
        << "(() => {"
        << "const v=" << volume << ";"
        << "window.__chiRhoAudioVolume=v;"
        << "const apply=(root)=>{"
        << "if(!root||!root.querySelectorAll)return;"
        << "root.querySelectorAll('audio,video').forEach((m)=>{"
        << "try{m.volume=window.__chiRhoAudioVolume;}catch(_e){}"
        << "});"
        << "};"
        << "apply(document);"
        << "if(!window.__chiRhoAudioVolumeObserver){"
        << "window.__chiRhoAudioVolumeObserver="
        << "new MutationObserver((records)=>{"
        << "for(const record of records){"
        << "for(const node of record.addedNodes){"
        << "if(!(node instanceof Element))continue;"
        << "if(node.matches&&node.matches('audio,video')){"
        << "try{node.volume=window.__chiRhoAudioVolume;}catch(_e){}"
        << "}"
        << "apply(node);"
        << "}"
        << "}"
        << "});"
        << "window.__chiRhoAudioVolumeObserver.observe("
        << "document.documentElement||document,"
        << "{childList:true,subtree:true});"
        << "}"
        << "})();";

    frame->ExecuteJavaScript(
        script.str(),
        frame->GetURL(),
        0);
  }

  void AudioVolumeOnUI(int volume_percent) {
    CEF_REQUIRE_UI_THREAD();

    if (volume_percent < 0) {
      volume_percent = 0;
    } else if (volume_percent > 100) {
      volume_percent = 100;
    }

    audio_volume_percent_ = volume_percent;

    if (!browser_) {
      return;
    }

    std::vector<CefString> frame_identifiers;
    browser_->GetFrameIdentifiers(frame_identifiers);

    for (
        const CefString& frame_identifier
        : frame_identifiers
    ) {
      ApplyAudioVolumeToFrame(
          browser_->GetFrameByIdentifier(
              frame_identifier));
    }
  }

  void MouseMoveOnUI(int x,
                     int y,
                     int input_modifiers,
                     bool mouse_leave) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_) {
      return;
    }

    CefMouseEvent event;
    event.x = x;
    event.y = y;
    event.modifiers = ToCefModifiers(input_modifiers);

    browser_->GetHost()->SendMouseMoveEvent(event, mouse_leave);
  }

  void MouseClickOnUI(int x,
                      int y,
                      int button,
                      bool mouse_up,
                      int click_count,
                      int input_modifiers) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_) {
      return;
    }

    CefMouseEvent event;
    event.x = x;
    event.y = y;
    event.modifiers = ToCefModifiers(input_modifiers);

    browser_->GetHost()->SendMouseClickEvent(
        event,
        ToCefMouseButton(button),
        mouse_up,
        click_count);
  }

  void MouseWheelOnUI(int x,
                      int y,
                      int delta_x,
                      int delta_y,
                      int input_modifiers) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_) {
      return;
    }

    CefMouseEvent event;
    event.x = x;
    event.y = y;
    event.modifiers = ToCefModifiers(input_modifiers);

    browser_->GetHost()->SendMouseWheelEvent(
        event, delta_x, delta_y);
  }

  void KeyOnUI(int kind,
               int windows_key_code,
               int native_key_code,
               int input_modifiers,
               int character) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_) {
      return;
    }

    CefKeyEvent event;
    event.windows_key_code = windows_key_code;
    event.native_key_code = native_key_code;
    event.modifiers = ToCefModifiers(input_modifiers);
    event.is_system_key = (input_modifiers & kInputAlt) != 0;

    if (character > 0 && character <= 0xFFFF) {
      event.character = static_cast<char16_t>(character);
      event.unmodified_character = static_cast<char16_t>(character);
    }

    switch (kind) {
      case 1:
        event.type = KEYEVENT_KEYUP;
        break;
      case 2:
        event.type = KEYEVENT_CHAR;
        break;
      case 0:
      default:
        event.type = KEYEVENT_RAWKEYDOWN;
        break;
    }

    browser_->GetHost()->SendKeyEvent(event);
  }

  void EditOnUI(std::string action) {
    CEF_REQUIRE_UI_THREAD();
    CefRefPtr<CefFrame> frame = context_frame_;
    if (!frame || !frame->IsValid()) {
      return;
    }
    if (action == "select-all") {
      frame->SelectAll();
    } else if (action == "cut") {
      frame->Cut();
    } else if (action == "copy") {
      frame->Copy();
    } else if (action == "paste") {
      frame->Paste();
    }
  }

  void CopySelectionOnUI() {
    CEF_REQUIRE_UI_THREAD();
    if (context_selection_.empty()) {
      return;
    }
    std::cout << "[CEF OSR] CLIPBOARD_TEXT text64="
              << CefBase64Encode(context_selection_.data(),
                                 context_selection_.size()).ToString()
              << std::endl;
    context_selection_.clear();
  }

 private:
  std::filesystem::path GetRoot() const {
    std::lock_guard<std::mutex> lock(package_mutex_);
    return package_root_;
  }

  void SetRoot(std::filesystem::path root) {
    std::lock_guard<std::mutex> lock(package_mutex_);
    package_root_ = std::move(root);
  }

  bool Allowed(const std::string& url) const {
    return !package_only_ ||
        crs_html_package::RequestAllowed(url, GetRoot());
  }

  // Read-only, bounded media telemetry. No remote debugging port or authored
  // script callback is exposed. Only the host can request this fixed expression.
  void OperatorOnUI(std::string packet_json, bool execute) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_ || !package_only_ || packet_json.size() > 4096) return;
    auto packet = CefParseJSON(packet_json, JSON_PARSER_RFC);
    if (!packet || packet->GetType() != VTYPE_DICTIONARY) return;
    auto data = packet->GetDictionary();
    auto frame = browser_->GetMainFrame();
    if (data->GetType("request") != VTYPE_INT || data->GetInt("request") <= 0 ||
        data->GetType("source") != VTYPE_STRING ||
        data->GetString("source") != frame->GetURL()) return;
    if (execute && (data->GetType("document") != VTYPE_INT ||
        data->GetInt("document") != operator_document_ ||
        data->GetType("action") != VTYPE_STRING ||
        data->GetString("action").ToString().size() > 128 ||
        data->GetType("menu_revision") != VTYPE_STRING ||
        data->GetString("menu_revision").ToString().size() > 128)) return;
    // Only this fixed operation is available. The packet is JSON data, never
    // executable source supplied by a package or by the operator window.
    const std::string operation = R"OPERATORJS(
async function(packet, execute) {
  // The Python UI has a five-second fallback. Also settle the DevTools
  // evaluation itself so a never-settling package Promise cannot keep later
  // evaluations in this document waiting behind it. This only bounds the
  // host request; package JavaScript cannot be forcibly canceled here.
  let timer;
  const operation = async () => {
  try {
    const api = window.ChiRhoOperatorControls;
    if (!api || ![1, 2].includes(api.version) || typeof api.getState !== 'function'
        || typeof api.activate !== 'function') return {ok:false};
    const inspect = input => {
      // Snapshot the package response once, then validate only plain JSON data.
      const raw = JSON.stringify(input);
      if (typeof raw !== 'string') throw Error('Invalid Controller');
      const state = JSON.parse(raw);
      const bytes = new TextEncoder().encode(raw).length;
      const idPattern = /^[A-Za-z0-9_.:-]{1,128}$/;
      const seen = new Set(), commands = new Map();
      const icons = new Set(['map','media','scripture','play','scene','camera',
        'announcements','person','baptism','choir','piano','standby','ending','transparent','idle','pin']);
      const fields = (obj, allowed) => {
        if (!obj || Array.isArray(obj) || typeof obj !== 'object'
            || Object.keys(obj).some(key => !allowed.includes(key))) throw Error('Invalid fields');
      };
      const label = text => {
        if (typeof text !== 'string' || !text.trim() || [...text].length > 160 || /[\x00-\x1f]/.test(text)) throw Error('Invalid label');
      };
      const ident = text => {
        if (typeof text !== 'string' || !idPattern.test(text) || /[\r\n]/.test(text)) throw Error('Invalid ID');
      };
      const common = obj => {
        ident(obj.id); label(obj.label);
        if (seen.has(obj.id) || ('enabled' in obj && typeof obj.enabled !== 'boolean')
            || ('icon' in obj && !icons.has(obj.icon))) throw Error('Invalid control');
        seen.add(obj.id);
        return obj.enabled !== false;
      };
      if (state.version !== api.version) throw Error('Version mismatch');
      label(state.title);ident(state.revision);
      if (state.version === 1) {
        fields(state, ['version','title','revision','items','current']);
        if (bytes > 16384 || !Array.isArray(state.items) || state.items.length < 1 || state.items.length > 128) throw Error('Invalid actions');
        for (const item of state.items) {
          fields(item, ['id','label','enabled']);
          if (common(item)) commands.set(item.id, {type:'button'});
        }
        if (state.current != null && (typeof state.current !== 'string' || !seen.has(state.current))) throw Error('Invalid current');
      } else {
        fields(state, ['version','title','revision','controls']);
        if (bytes > 65536 || !Array.isArray(state.controls) || state.controls.length < 1 || state.controls.length > 64) throw Error('Invalid controls');
        let count = 0;
        const branch = (node, depth, parentEnabled, leaves) => {
          if (++count > 1024 || depth > 16) throw Error('Tree exceeds limits');
          fields(node, ['id','label','enabled','icon','children']);
          const enabled = common(node) && parentEnabled;
          if ('children' in node) {
            if (!Array.isArray(node.children) || !node.children.length) throw Error('Invalid branch');
            for (const child of node.children) branch(child, depth+1, enabled, leaves);
          } else {
            leaves.add(node.id);
            if (enabled) commands.set(node.id, {type:'button'});
          }
        };
        for (const control of state.controls) {
          const extras = {button:[], tree:['nodes','current'], checkbox:['value'], select:['value','options']};
          if (!Object.hasOwn(extras, control?.type)) throw Error('Unsupported control');
          fields(control, ['type','id','label','enabled',...(control.type === 'button' ? ['icon'] : []),...extras[control.type]]);
          const enabled = common(control);
          if (control.type === 'tree') {
            if (!Array.isArray(control.nodes) || !control.nodes.length) throw Error('Invalid roots');
            const leaves = new Set();
            for (const node of control.nodes) branch(node, 1, enabled, leaves);
            if (control.current != null && (typeof control.current !== 'string' || !leaves.has(control.current))) throw Error('Invalid current');
          } else if (control.type === 'select') {
            if (!Array.isArray(control.options) || control.options.length < 1 || control.options.length > 128) throw Error('Invalid options');
            const all = new Set(), available = new Set();
            for (const option of control.options) {
              fields(option, ['id','label','enabled']);ident(option.id);label(option.label);
              if (all.has(option.id) || ('enabled' in option && typeof option.enabled !== 'boolean')) throw Error('Invalid option');
              all.add(option.id);if (option.enabled !== false) available.add(option.id);
            }
            if (typeof control.value !== 'string' || !all.has(control.value)) throw Error('Invalid selection');
            if (enabled) commands.set(control.id, {type:'select', available});
          } else if (control.type === 'checkbox') {
            if (typeof control.value !== 'boolean') throw Error('Invalid checkbox');
            if (enabled) commands.set(control.id, {type:'checkbox'});
          } else if (enabled) commands.set(control.id, {type:'button'});
        }
      }
      return {state, commands};
    };
    const before = inspect(await api.getState());
    if (window.ChiRhoOperatorControls !== api) return {ok:false};
    if (execute) {
      if (before.state.revision !== packet.menu_revision) return {ok:false};
      const command = before.commands.get(packet.action);
      const hasValue = Object.hasOwn(packet, 'value');
      if (!command || (command.type === 'button' && hasValue)
          || (command.type === 'checkbox' && typeof packet.value !== 'boolean')
          || (command.type === 'select' && (typeof packet.value !== 'string' || !command.available.has(packet.value)))) return {ok:false};
      if (hasValue) await api.activate(packet.action, packet.value);
      else await api.activate(packet.action);
      // Reject replacement of the API/document's action surface mid-operation.
      if (window.ChiRhoOperatorControls !== api) return {ok:false};
      return {ok:true, state:inspect(await api.getState()).state};
    }
    return {ok:true, state:before.state};
  } catch (_) { return {ok:false}; }
  };
  try {
    return await Promise.race([
      operation(),
      new Promise(resolve => { timer = setTimeout(() => resolve({ok:false}), 4500); })
    ]);
  } finally { clearTimeout(timer); }
}
    )OPERATORJS";
    auto params = CefDictionaryValue::Create();
    params->SetString("expression", "(" + operation + ")(" +
        CefWriteJSON(packet, JSON_WRITER_DEFAULT).ToString() + "," +
        (execute ? "true" : "false") + ")");
    params->SetBool("returnByValue", true);
    params->SetBool("awaitPromise", true);
    operator_request_ = data->GetInt("request");
    operator_generation_ = operator_document_;
    operator_url_ = frame->GetURL();
    operator_message_ = browser_->GetHost()->ExecuteDevToolsMethod(0, "Runtime.evaluate", params);
  }

  void ViewStateOnUI(std::string packet_json, bool restore) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_ || !package_only_ || packet_json.size() > 65536) return;
    auto packet = CefParseJSON(packet_json, JSON_PARSER_RFC);
    if (!packet || packet->GetType() != VTYPE_DICTIONARY) return;
    auto data = packet->GetDictionary();
    auto frame = browser_->GetMainFrame();
    if (!frame || data->GetType("request") != VTYPE_INT || data->GetInt("request") <= 0 ||
        data->GetType("source") != VTYPE_STRING || data->GetString("source") != frame->GetURL() ||
        data->GetType("schema") != VTYPE_STRING || data->GetString("schema").ToString().empty() ||
        data->GetString("schema").ToString().size() > 128) return;
    if (restore && (data->GetType("document") != VTYPE_INT ||
        data->GetInt("document") != operator_document_ || data->GetType("view") != VTYPE_DICTIONARY)) return;
    auto params = CefDictionaryValue::Create();
    params->SetString("expression", "(" + std::string(kCrsViewStateOperation) + ")(" +
        CefWriteJSON(packet, JSON_WRITER_DEFAULT).ToString() + "," + (restore ? "true" : "false") + ")");
    params->SetBool("returnByValue", true);
    params->SetBool("awaitPromise", true);
    view_request_ = data->GetInt("request");
    view_restore_ = restore;
    view_generation_ = operator_document_;
    view_url_ = frame->GetURL();
    view_message_ = browser_->GetHost()->ExecuteDevToolsMethod(0, "Runtime.evaluate", params);
  }

  void MediaStateOnUI(int request) {
    CEF_REQUIRE_UI_THREAD();
    if (!browser_ || request <= 0) return;
    media_request_ = request;
    media_url_ = browser_->GetMainFrame()->GetURL();
    auto params = CefDictionaryValue::Create();
    params->SetString("expression", R"JS(
      Array.from(document.querySelectorAll('audio,video')).slice(0,8).map((m,index)=>({
        index, kind:m.tagName, id:String(m.id||'').slice(0,128),
        time:Number.isFinite(m.currentTime)?m.currentTime:0,
        duration:Number.isFinite(m.duration)?m.duration:null,
        paused:m.paused, ended:m.ended, volume:m.volume, muted:m.muted,
        rate:m.playbackRate, loop:m.loop, ready:m.readyState
      }))
    )JS");
    params->SetBool("returnByValue", true);
    media_message_ = browser_->GetHost()->ExecuteDevToolsMethod(
        0, "Runtime.evaluate", params);
  }

  void OnDevToolsMethodResult(CefRefPtr<CefBrowser> browser, int message_id,
                             bool success, const void* result,
                             size_t result_size) override {
    CEF_REQUIRE_UI_THREAD();
    if (message_id == view_message_ && view_request_) {
      const int request = view_request_;
      view_request_ = 0;
      if (!success || !result || result_size > 65536 || !browser_ ||
          view_generation_ != operator_document_ || browser_->GetMainFrame()->GetURL() != view_url_) return;
      auto parsed = CefParseJSON(std::string(static_cast<const char*>(result), result_size), JSON_PARSER_RFC);
      if (!parsed || parsed->GetType() != VTYPE_DICTIONARY) return;
      auto dict = parsed->GetDictionary();
      if (dict->GetType("result") != VTYPE_DICTIONARY) return;
      auto value = dict->GetDictionary("result");
      if (value->GetType("value") != VTYPE_DICTIONARY) return;
      auto reply_value = value->GetDictionary("value");
      const bool repaint = view_restore_ && reply_value->GetBool("ok");
      auto envelope = CefDictionaryValue::Create();
      envelope->SetInt("request", request);
      envelope->SetInt("document", operator_document_);
      envelope->SetDictionary("value", reply_value);
      // The restored DOM may already have painted during the awaited RAFs.
      // Publish a framebuffer fence and request another paint, so Qt can reveal
      // as soon as it has pixels beyond that fence in either arrival order.
      if (repaint) envelope->SetString("after_frame", std::to_string(frame_buffer_.sequence()));
      auto out = CefValue::Create(); out->SetDictionary(envelope);
      std::cout << "[CEF OSR] VIEW_STATE " << CefWriteJSON(out, JSON_WRITER_DEFAULT).ToString() << std::endl;
      if (repaint) browser_->GetHost()->Invalidate(PET_VIEW);
      return;
    }
    if (message_id == operator_message_ && operator_request_) {
      const int request = operator_request_;
      operator_request_ = 0;
      if (!success || !result || result_size > 131072 || !browser_ ||
          operator_generation_ != operator_document_ ||
          browser_->GetMainFrame()->GetURL() != operator_url_) return;
      auto parsed = CefParseJSON(std::string(static_cast<const char*>(result), result_size), JSON_PARSER_RFC);
      if (!parsed || parsed->GetType() != VTYPE_DICTIONARY) return;
      auto dict = parsed->GetDictionary();
      if (dict->GetType("result") != VTYPE_DICTIONARY) return;
      auto value = dict->GetDictionary("result");
      if (value->GetType("value") != VTYPE_DICTIONARY) return;
      auto envelope = CefDictionaryValue::Create();
      envelope->SetInt("request", request);
      envelope->SetInt("document", operator_document_);
      envelope->SetDictionary("value", value->GetDictionary("value"));
      auto out = CefValue::Create(); out->SetDictionary(envelope);
      std::cout << "[CEF OSR] OPERATOR_STATE "
                << CefWriteJSON(out, JSON_WRITER_DEFAULT).ToString() << std::endl;
      return;
    }
    if (message_id != media_message_ || !media_request_) return;
    const int request = media_request_;
    media_request_ = 0;
    if (!success || !result || result_size > 16384 || !browser_ ||
        browser_->GetMainFrame()->GetURL() != media_url_) return;
    auto parsed = CefParseJSON(std::string(static_cast<const char*>(result),
                                         result_size), JSON_PARSER_RFC);
    if (!parsed || parsed->GetType() != VTYPE_DICTIONARY) return;
    auto dict = parsed->GetDictionary();
    if (!dict->HasKey("result") || dict->GetType("result") != VTYPE_DICTIONARY) return;
    auto value = dict->GetDictionary("result");
    if (value->GetType("value") != VTYPE_LIST) return;
    auto envelope = CefDictionaryValue::Create();
    envelope->SetInt("request", request);
    envelope->SetList("media", value->GetList("value"));
    auto out = CefValue::Create(); out->SetDictionary(envelope);
    std::cout << "[CEF OSR] MEDIA_STATE "
              << CefWriteJSON(out, JSON_WRITER_DEFAULT).ToString() << std::endl;
  }

  void StartCommandReader() {
    if (command_reader_started_.exchange(true)) {
      return;
    }

    std::cout << "[CEF OSR] OPERATOR_BRIDGE 2" << std::endl;
    std::cout << "[CEF OSR] VIEW_BRIDGE 1" << std::endl;
    const bool queue_thumbnail_repaint = !package_only_ &&
        CefCommandLine::GetGlobalCommandLine()->HasSwitch("queue-thumbnail-repaint");
    if (queue_thumbnail_repaint) {
      std::cout << "[CEF OSR] QUEUE_THUMBNAIL_REPAINT 1" << std::endl;
    }
    CefRefPtr<OsrClient> self(this);

    std::thread([self, queue_thumbnail_repaint]() {
      std::string line;

      while (std::getline(std::cin, line)) {
        if (line == "close") {
          CefPostTask(
              TID_UI,
              base::BindOnce(&OsrClient::CloseOnUI, self));
          return;
        }

        if (line == "hide") {
          CefPostTask(
              TID_UI,
              base::BindOnce(&OsrClient::HiddenOnUI, self, true));
          continue;
        }

        if (line == "show") {
          CefPostTask(
              TID_UI,
              base::BindOnce(&OsrClient::HiddenOnUI, self, false));
          continue;
        }

        constexpr const char* kRepaintPrefix = "queue-thumbnail-repaint ";
        if (queue_thumbnail_repaint && line.rfind(kRepaintPrefix, 0) == 0) {
          std::istringstream input(line.substr(std::strlen(kRepaintPrefix)));
          uint64_t request = 0;
          if (input >> request && request > 0) {
            CefPostTask(TID_UI, base::BindOnce(
                &OsrClient::QueueThumbnailRepaintOnUI, self, request));
          }
          continue;
        }

        if (line.rfind("view-state ", 0) == 0 || line.rfind("view-restore ", 0) == 0) {
          const bool restore = line.rfind("view-restore ", 0) == 0;
          const size_t prefix = restore ? 13 : 11;
          if (line.size() <= 65536) {
            CefPostTask(TID_UI, base::BindOnce(&OsrClient::ViewStateOnUI, self, line.substr(prefix), restore));
          }
          continue;
        }

        if (line.rfind("operator-state ", 0) == 0 || line.rfind("operator-action ", 0) == 0) {
          const bool execute = line.rfind("operator-action ", 0) == 0;
          const size_t prefix = execute ? 16 : 15;
          if (line.size() <= 4096) {
            CefPostTask(TID_UI, base::BindOnce(&OsrClient::OperatorOnUI, self, line.substr(prefix), execute));
          }
          continue;
        }

        if (line.rfind("media-state ", 0) == 0) {
          std::istringstream input(line.substr(12));
          int request = 0;
          if (input >> request && request > 0) {
            CefPostTask(TID_UI, base::BindOnce(&OsrClient::MediaStateOnUI, self, request));
          }
          continue;
        }

        constexpr const char* kPackagePrefix = "load-package ";
        if (line.rfind(kPackagePrefix, 0) == 0) {
          std::istringstream input(line.substr(std::strlen(kPackagePrefix)));
          std::string root_url;
          if (input >> root_url) {
            std::string url;
            std::getline(input >> std::ws, url);
            if (!url.empty()) {
              CefPostTask(TID_UI, base::BindOnce(
                  &OsrClient::LoadPackageOnUI, self,
                  std::move(root_url), std::move(url)));
            }
          }
          continue;
        }

        constexpr const char* kLoadPrefix = "load ";
        if (line.rfind(kLoadPrefix, 0) == 0) {
          std::string url =
              line.substr(std::strlen(kLoadPrefix));
          CefPostTask(
              TID_UI,
              base::BindOnce(
                  &OsrClient::LoadOnUI, self, std::move(url)));
          continue;
        }

        if (line.rfind("focus ", 0) == 0) {
          std::istringstream input(line.substr(6));
          int focused = 0;
          if (input >> focused) {
            CefPostTask(
                TID_UI,
                base::BindOnce(
                    &OsrClient::FocusOnUI, self, focused != 0));
          }
          continue;
        }

        if (line.rfind("mute ", 0) == 0) {
          std::istringstream input(line.substr(5));
          int muted = 0;
          if (input >> muted) {
            CefPostTask(
                TID_UI,
                base::BindOnce(
                    &OsrClient::AudioMutedOnUI, self, muted != 0));
          }
          continue;
        }

        if (line.rfind("volume ", 0) == 0) {
          std::istringstream input(line.substr(7));
          int volume_percent = 100;
          if (input >> volume_percent) {
            CefPostTask(
                TID_UI,
                base::BindOnce(
                    &OsrClient::AudioVolumeOnUI,
                    self,
                    volume_percent));
          }
          continue;
        }

        if (line.rfind("move ", 0) == 0) {
          std::istringstream input(line.substr(5));
          int x = 0;
          int y = 0;
          int modifiers = 0;
          int leave = 0;

          if (input >> x >> y >> modifiers >> leave) {
            CefPostTask(
                TID_UI,
                base::BindOnce(
                    &OsrClient::MouseMoveOnUI,
                    self,
                    x,
                    y,
                    modifiers,
                    leave != 0));
          }
          continue;
        }

        if (line.rfind("click ", 0) == 0) {
          std::istringstream input(line.substr(6));
          int x = 0;
          int y = 0;
          int button = 1;
          int mouse_up = 0;
          int click_count = 1;
          int modifiers = 0;

          if (input >> x >> y >> button >> mouse_up
                    >> click_count >> modifiers) {
            CefPostTask(
                TID_UI,
                base::BindOnce(
                    &OsrClient::MouseClickOnUI,
                    self,
                    x,
                    y,
                    button,
                    mouse_up != 0,
                    click_count,
                    modifiers));
          }
          continue;
        }

        if (line.rfind("wheel ", 0) == 0) {
          std::istringstream input(line.substr(6));
          int x = 0;
          int y = 0;
          int delta_x = 0;
          int delta_y = 0;
          int modifiers = 0;

          if (input >> x >> y >> delta_x >> delta_y >> modifiers) {
            CefPostTask(
                TID_UI,
                base::BindOnce(
                    &OsrClient::MouseWheelOnUI,
                    self,
                    x,
                    y,
                    delta_x,
                    delta_y,
                    modifiers));
          }
          continue;
        }

        if (line.rfind("key ", 0) == 0) {
          std::istringstream input(line.substr(4));
          int kind = 0;
          int windows_key_code = 0;
          int native_key_code = 0;
          int modifiers = 0;
          int character = 0;

          if (input >> kind >> windows_key_code
                    >> native_key_code >> modifiers >> character) {
            CefPostTask(
                TID_UI,
                base::BindOnce(
                    &OsrClient::KeyOnUI,
                    self,
                    kind,
                    windows_key_code,
                    native_key_code,
                    modifiers,
                    character));
          }
          continue;
        }

        constexpr const char* kEditPrefix = "edit ";
        if (line.rfind(kEditPrefix, 0) == 0) {
          std::string action = line.substr(std::strlen(kEditPrefix));
          if (action == "select-all" || action == "cut" ||
              action == "copy" || action == "paste") {
            CefPostTask(TID_UI, base::BindOnce(
                &OsrClient::EditOnUI, self, std::move(action)));
          }
          continue;
        }

        if (line == "copy-selected") {
          CefPostTask(TID_UI, base::BindOnce(
              &OsrClient::CopySelectionOnUI, self));
          continue;
        }

        if (line == "ping") {
          std::cout << "[CEF OSR] PONG" << std::endl;
          continue;
        }

        if (!line.empty()) {
          std::cerr << "[CEF OSR] unknown command: "
                    << line << std::endl;
        }
      }

      // Parent closed stdin. Retire the browser rather than leaving a CEF
      // process family orphaned behind CRS.
      CefPostTask(
          TID_UI,
          base::BindOnce(&OsrClient::CloseOnUI, self));
    }).detach();
  }

  std::string frame_path_;
  int width_ = 1280;
  int height_ = 720;
  SharedFrameBuffer frame_buffer_;
  // Request ID and completed framebuffer sequence before invalidation.
  std::optional<std::pair<uint64_t, uint64_t>> queue_thumbnail_repaint_;
  CefRefPtr<CefBrowser> browser_;
  CefRefPtr<CefFrame> context_frame_;
  std::string context_selection_;
  const bool package_only_ = false;
  mutable std::mutex package_mutex_;
  std::filesystem::path package_root_;
  std::optional<std::pair<std::filesystem::path, std::string>>
      pending_package_;
  int audio_volume_percent_ = 100;
  CefRefPtr<CefRegistration> media_observer_;
  int operator_document_ = 1;
  int operator_generation_ = 0;
  int operator_request_ = 0;
  int operator_message_ = 0;
  CefString operator_url_;
  int view_request_ = 0;
  bool view_restore_ = false;
  int view_message_ = 0;
  int view_generation_ = 0;
  CefString view_url_;
  int media_request_ = 0;
  int media_message_ = 0;
  CefString media_url_;
  std::unique_ptr<crs_audio::Transport> audio_transport_;
  std::atomic<uint32_t> audio_generation_{0};
  std::atomic<bool> audio_format_ok_{false};
  std::atomic<bool> command_reader_started_{false};

  IMPLEMENT_REFCOUNTING(OsrClient);
  DISALLOW_COPY_AND_ASSIGN(OsrClient);
};

class OsrApp final : public CefApp,
                     public CefBrowserProcessHandler {
 public:
  OsrApp(std::string url,
         std::string frame_path,
         int width,
         int height,
         int fps,
         bool package_only,
         std::string package_root_url,
         int audio_port, std::string audio_token)
      : url_(std::move(url)),
        package_only_(package_only),
        package_root_url_(std::move(package_root_url)),
        frame_path_(std::move(frame_path)),
        width_(width),
        height_(height),
        fps_(fps), audio_port_(audio_port), audio_token_(std::move(audio_token)) {}

  CefRefPtr<CefBrowserProcessHandler> GetBrowserProcessHandler() override {
    return this;
  }

  void OnContextInitialized() override {
    CEF_REQUIRE_UI_THREAD();

    client_ = new OsrClient(frame_path_, width_, height_,
                            package_only_, package_root_url_, audio_port_, audio_token_);
    if (!client_->InitializeFrameBuffer()) {
      std::cerr
          << "[CEF OSR] framebuffer initialization failed"
          << std::endl;
      CefQuitMessageLoop();
      return;
    }

    CefWindowInfo window_info;
    window_info.SetAsWindowless(kNullWindowHandle);

    // Keep the same portable bitmap OnPaint protocol on Linux and Windows.
    window_info.shared_texture_enabled = false;

    CefBrowserSettings browser_settings;
    browser_settings.windowless_frame_rate = fps_;
    browser_settings.background_color = 0x00000000;

    std::cout << "[CEF OSR] CREATE url=" << url_
              << " fps=" << fps_
              << " framebuffer=" << frame_path_
              << std::endl;

    CefBrowserHost::CreateBrowser(
        window_info,
        client_,
        url_,
        browser_settings,
        nullptr,
        nullptr);
  }

 private:
  std::string url_;
  bool package_only_ = false;
  std::string package_root_url_;
  std::string frame_path_;
  int width_ = 1280;
  int height_ = 720;
  int fps_ = 60;
  int audio_port_ = 0;
  std::string audio_token_;
  CefRefPtr<OsrClient> client_;

  IMPLEMENT_REFCOUNTING(OsrApp);
  DISALLOW_COPY_AND_ASSIGN(OsrApp);
};

}  // namespace

// Chromium changes the stack canary after Linux zygote forks when
// --change-stack-guard-on-fork=enable is active. main() is on that call stack,
// so it must not retain a pre-fork stack canary. This matches current CEF's
// cefsimple Linux entry point and fixes utility-process __stack_chk_fail aborts.
#if defined(_WIN32)
CEF_BOOTSTRAP_EXPORT int RunConsoleMain(
    int argc, char* argv[], void* sandbox_info,
    cef_version_info_t* /*version_info*/) {
  // bootstrapc.exe owns sandbox initialization for the browser and children.
  // Refuse a missing sandbox context; there is no unsandboxed Windows route.
  if (!sandbox_info) {
    std::cerr << "[CEF OSR] bootstrap sandbox context is missing" << std::endl;
    return 2;
  }
  (void)argc;
  (void)argv;
  CefMainArgs main_args(::GetModuleHandleW(nullptr));
#else
NO_STACK_PROTECTOR
int main(int argc, char* argv[]) {
  void* sandbox_info = nullptr;
  CefMainArgs main_args(argc, argv);
#endif

  const int subprocess_code =
      CefExecuteProcess(main_args, nullptr, sandbox_info);
  if (subprocess_code >= 0) {
    return subprocess_code;
  }

#if defined(__linux__)
  // Match the known-good V17 Linux CEF bootstrap.
  XSetErrorHandler(XErrorHandlerImpl);
  XSetIOErrorHandler(XIOErrorHandlerImpl);
#endif

  CefRefPtr<CefCommandLine> command_line =
      CefCommandLine::CreateCommandLine();
#if defined(_WIN32)
  // The console bootstrap argv uses the ANSI code page. Parse the native
  // Unicode command line so portable workspaces can contain non-ASCII names.
  command_line->InitFromString(::GetCommandLineW());
#else
  command_line->InitFromArgv(argc, argv);
#endif

  const std::string url =
      command_line->GetSwitchValue("url").ToString();
  const std::string frame_path =
      command_line->GetSwitchValue("frame-file").ToString();
  const int width =
      ParseIntSwitch(command_line, "width", 1280);
  const int height =
      ParseIntSwitch(command_line, "height", 720);
  const int fps =
      ParseIntSwitch(command_line, "fps", 60);
  const std::string root_cache_path =
      command_line->GetSwitchValue("root-cache-path").ToString();
  const bool package_only = command_line->HasSwitch("html-package-only");
  const std::string package_root_url =
      command_line->GetSwitchValue("package-root").ToString();

  if (url.empty() || frame_path.empty()) {
    std::cerr
        << "Usage: crs_cef_osr_helper "
        << "--url=<file-or-http-url> "
        << "--frame-file=/path/to/frame.bin "
        << "[--width=1280 --height=720 --fps=60 "
        << "--root-cache-path=/path/to/crs-cache]"
        << std::endl;
    return 2;
  }

  int audio_port = 0;
  std::string audio_token;
  const char* audio_port_env = std::getenv("CRS_AUDIO_PORT");
  const char* audio_token_env = std::getenv("CRS_AUDIO_TOKEN");
  if (audio_port_env || audio_token_env) {
    crs_audio::ParsePort(audio_port_env, audio_port);
    audio_token = audio_token_env ? audio_token_env : "";
    if (audio_port < 1 || audio_port > 65535 || audio_token.size() != 32 ||
        !std::all_of(audio_token.begin(), audio_token.end(), [](char ch) {
          return (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f');
        })) {
      std::cerr << "[CEF Audio] invalid transport parameters" << std::endl;
      return 2;
    }
  }

  CefSettings settings;

#if !defined(CEF_USE_SANDBOX) && !defined(CEF_USE_BOOTSTRAP)
  // Unsandboxed legacy/reference builds set this; v1.11 sandbox builds do not.
  settings.no_sandbox = true;
#endif

#if CHROME_VERSION_MAJOR < 128
  // CEF 127 reference path used the legacy Alloy bootstrap explicitly.
  // M128+ removed CefSettings.chrome_runtime; SetAsWindowless() selects the
  // appropriate Alloy-style OSR window behavior on the modern Chrome bootstrap.
  settings.chrome_runtime = false;
#endif
  settings.windowless_rendering_enabled = true;
  settings.log_severity = LOGSEVERITY_WARNING;
  if (!root_cache_path.empty()) {
    CefString(&settings.root_cache_path) = root_cache_path;
    CefString(&settings.cache_path) = root_cache_path;
  }

  std::cout << "[CEF OSR] VERSION"
            << " cef=" << CEF_VERSION
            << " chromium="
            << CHROME_VERSION_MAJOR << "."
            << CHROME_VERSION_MINOR << "."
            << CHROME_VERSION_BUILD << "."
            << CHROME_VERSION_PATCH
            << " sandbox="
#if defined(CEF_USE_SANDBOX) || defined(CEF_USE_BOOTSTRAP)
            << "on"
#else
            << "off"
#endif
            << std::endl;

  CefRefPtr<OsrApp> app =
      new OsrApp(url, frame_path, width, height, fps,
                 package_only, package_root_url, audio_port, audio_token);

  if (!CefInitialize(main_args, settings, app, sandbox_info)) {
    std::cerr << "[CEF OSR] CefInitialize failed" << std::endl;
    return CefGetExitCode();
  }

  CefRunMessageLoop();
  CefShutdown();
  return 0;
}
