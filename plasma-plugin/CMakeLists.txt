cmake_minimum_required(VERSION 3.16)
project(kcardcal-plasma-plugin)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_AUTOMOC ON)
set(OpenGL_GL_PREFERENCE LEGACY)

if(NOT TARGET OpenGL::GL)
    add_library(OpenGL::GL INTERFACE IMPORTED)
    set(WrapOpenGL_FOUND TRUE)
endif()

find_package(ECM REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})

include(KDEInstallDirs)
include(KDECMakeSettings)

find_package(Qt6 REQUIRED COMPONENTS Core Gui)
find_package(KF6 REQUIRED COMPONENTS Declarative CalendarCore)

add_library(kcardcal_events MODULE kcardcalplugin.cpp)

target_link_libraries(kcardcal_events
    Qt6::Core
    Qt6::Gui
    KF6::CalendarEvents
    KF6::CalendarCore
)

install(TARGETS kcardcal_events DESTINATION ${KDE_INSTALL_PLUGINDIR}/plasmacalendarplugins)
