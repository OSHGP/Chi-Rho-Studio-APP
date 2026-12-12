# Portions adapted from CEF's tests/cefsimple/CMakeLists.txt.in.
# Copyright (c) 2014 The Chromium Embedded Framework Authors. All rights
# reserved. The adapted portions are governed by a BSD-style license.
# See LICENSE-CEF.txt for the full terms.
# CRS-authored portions: MPL-2.0 (see ../LICENSE).

cmake_minimum_required(VERSION 3.21)

project(crs_cef_custom_html_osr_proto LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(CEF_ROOT "" CACHE PATH "Path to CEF binary distribution")
if(NOT CEF_ROOT)
  message(FATAL_ERROR "Set -DCEF_ROOT=/path/to/a CEF standard binary distribution")
endif()

# v1.11 production-hardening gate: enable Chromium/CEF subprocess sandboxing.
# On modern Linux Chromium should prefer unprivileged user namespaces + seccomp.
# The chrome-sandbox SUID helper is retained only as an optional fallback.
set(USE_SANDBOX ON CACHE BOOL "Enable CEF/Chromium subprocess sandboxing" FORCE)

list(APPEND CMAKE_MODULE_PATH "${CEF_ROOT}/cmake")
find_package(CEF REQUIRED)

if(NOT OS_LINUX AND NOT OS_WINDOWS)
  message(FATAL_ERROR "The CRS CEF helper supports Linux and Windows x64")
endif()

if(OS_WINDOWS)
  if(NOT MSVC OR NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "Windows requires MSVC and an x64 CEF distribution")
  endif()
  file(STRINGS "${CEF_ROOT}/include/cef_version.h" CRS_CEF_VERSION
       REGEX "^#define CEF_VERSION ")
  if(NOT CRS_CEF_VERSION STREQUAL
      "#define CEF_VERSION \"151.3.17+gf059e67+chromium-151.0.7922.138\"")
    message(FATAL_ERROR "Use the pinned CRS CEF 151.3.17 Windows x64 SDK")
  endif()
endif()

add_subdirectory(
  "${CEF_LIBCEF_DLL_WRAPPER_PATH}"
  "${CMAKE_BINARY_DIR}/libcef_dll_wrapper"
)

ADD_LOGICAL_TARGET("libcef_lib" "${CEF_LIB_DEBUG}" "${CEF_LIB_RELEASE}")
SET_CEF_TARGET_OUT_DIR()

set(CEF_TARGET "crs_cef_osr_helper")

if(OS_WINDOWS)
  # CEF M138+ supplies sandbox initialization in bootstrapc.exe. The client
  # exports RunConsoleMain and passes that sandbox context into CEF.
  add_library(${CEF_TARGET} SHARED src/crs_cef_osr_helper.cpp)
  SET_LIBRARY_TARGET_PROPERTIES(${CEF_TARGET})
  target_compile_options(${CEF_TARGET} PRIVATE /utf-8)
  COPY_SINGLE_FILE(${CEF_TARGET} "${CEF_BINARY_DIR}/bootstrapc.exe"
                   "${CEF_TARGET_OUT_DIR}/${CEF_TARGET}.exe")
else()
  add_executable(${CEF_TARGET} src/crs_cef_osr_helper.cpp)
  SET_EXECUTABLE_TARGET_PROPERTIES(${CEF_TARGET})
endif()

add_dependencies(${CEF_TARGET} libcef_dll_wrapper)

target_link_libraries(${CEF_TARGET} PRIVATE
  libcef_lib
  libcef_dll_wrapper
  ${CEF_STANDARD_LIBS}
)

# IMPORTANT:
# Match the packaging behavior of the working V17 probe. libcef.so must be
# loaded from beside the executable, and ICU/resources must be copied beside
# that same executable. Otherwise Chromium can fail in CefInitialize() with:
#
#   Invalid file descriptor to ICU data received.
if(OS_LINUX)
  set_target_properties(${CEF_TARGET} PROPERTIES
    INSTALL_RPATH "$ORIGIN"
    BUILD_WITH_INSTALL_RPATH TRUE
    RUNTIME_OUTPUT_DIRECTORY "${CEF_TARGET_OUT_DIR}"
  )
endif()

COPY_FILES(
  "${CEF_TARGET}"
  "${CEF_BINARY_FILES}"
  "${CEF_BINARY_DIR}"
  "${CEF_TARGET_OUT_DIR}"
)

COPY_FILES(
  "${CEF_TARGET}"
  "${CEF_RESOURCE_FILES}"
  "${CEF_RESOURCE_DIR}"
  "${CEF_TARGET_OUT_DIR}"
)

if(EXISTS "${CEF_BINARY_DIR}/libminigbm.so")
  COPY_FILES(
    "${CEF_TARGET}"
    "libminigbm.so"
    "${CEF_BINARY_DIR}"
    "${CEF_TARGET_OUT_DIR}"
  )
endif()

if(OS_LINUX)
  SET_LINUX_SUID_PERMISSIONS(
    "${CEF_TARGET}"
    "${CEF_TARGET_OUT_DIR}/chrome-sandbox"
  )
else()
  SET_LPAC_ACLS(${CEF_TARGET})
endif()

option(CRS_BUILD_FRAMEBUFFER_TEST "Build the standalone framebuffer test" OFF)
if(CRS_BUILD_FRAMEBUFFER_TEST)
  add_executable(crs_framebuffer_test ../tests/test_cef_shared_framebuffer.cpp)
  if(OS_WINDOWS)
    target_compile_definitions(crs_framebuffer_test PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(crs_framebuffer_test PRIVATE /utf-8)
  endif()
endif()
